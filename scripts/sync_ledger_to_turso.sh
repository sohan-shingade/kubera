#!/bin/bash
# Sync local firm/ledger.db → Turso kubera-ledger.
# Wipes the remote DB and reuploads — small data volumes (~1MB), so a full
# rewrite is simpler than tracking deltas. Runs from launchd every 2hrs.
#
# Logs to /tmp/kubera-sync.log (last run only).
#
# Manual run: bash "$HOME/Library/Application Support/Kubera/sync.sh"

set -eu

LEDGER="/Users/sohan/Documents/kubera_dev/kubera-dashboard/firm/ledger.db"
FLINT_DUCKDB="/Users/sohan/Documents/kubera_dev/kubera-dashboard/data/flint.duckdb"
DB_NAME="kubera-ledger"
DUMP="/tmp/kubera-sync-dump.sql"
LOG="/tmp/kubera-sync.log"
TURSO="/Users/sohan/.turso/turso"
PYTHON="/opt/homebrew/Caskroom/miniconda/base/bin/python3"

exec >"$LOG" 2>&1
echo "[sync] $(date -u +%FT%TZ) start"

if [ ! -f "$LEDGER" ]; then
  echo "[sync] ledger not found at $LEDGER, abort"
  exit 1
fi

# Snapshot the aggregate paper-equity curve from Flint's DuckDB into the
# kubera ledger before dumping, so the public mirror can render the
# chart from Turso (Flint isn't reachable from Vercel). Curve is
# forward-filled per session so stopped sessions don't drop a cliff.
"$PYTHON" - <<'PY'
import os, sqlite3, shutil
LEDGER  = "/Users/sohan/Documents/kubera_dev/kubera-dashboard/firm/ledger.db"
SRC     = "/Users/sohan/Documents/kubera_dev/kubera-dashboard/data/flint.duckdb"
SNAP    = "/tmp/flint_snap_for_sync.duckdb"

con = sqlite3.connect(LEDGER)
con.execute(
    "CREATE TABLE IF NOT EXISTS paper_equity_snapshots ("
    "  ts INTEGER PRIMARY KEY, equity REAL NOT NULL, refreshed_at TEXT NOT NULL)"
)
con.execute("DELETE FROM paper_equity_snapshots")

if not os.path.exists(SRC):
    print("[sync] flint.duckdb missing; skipping equity snapshot")
    con.commit(); con.close()
    raise SystemExit(0)

# Snapshot copy so we don't fight the live writer's exclusive lock.
shutil.copy(SRC, SNAP)
wal = SRC + ".wal"
if os.path.exists(wal):
    shutil.copy(wal, SNAP + ".wal")

try:
    import duckdb
except ImportError:
    print("[sync] duckdb not installed; skipping equity snapshot")
    con.commit(); con.close()
    raise SystemExit(0)

dconn = duckdb.connect(SNAP)
# Restrict to sessions kubera currently tracks PLUS their immediate
# predecessor (so the curve covers prior risk_stopped runs whose PnL is
# rolled into paper_pnl_baseline_usd). Killed sessions from earlier
# operator wipes shouldn't sum in.
current = {r[0] for r in con.execute(
    "SELECT venue_paper_id FROM strategies WHERE venue_paper_id IS NOT NULL"
).fetchall()}
all_paper = {r[0] for r in dconn.execute(
    "SELECT session_id FROM paper_sessions WHERE status IN ('live','risk_stopped')"
).fetchall()}
# Both current AND prior risk_stopped sessions contribute to lifetime
# PnL. We compute per-session PnL (equity - initial_capital) so each
# session contributes 0 at start and accumulates from there — no
# double-counting of capital.
allowed = current | all_paper
if not allowed:
    print("[sync] no current sessions; snapshot empty")
    con.commit(); con.close(); dconn.close()
    raise SystemExit(0)
ph = ",".join(["?"] * len(allowed))
rows = dconn.execute(
    f"SELECT session_id, ts, equity FROM paper_equity_history "
    f"WHERE equity IS NOT NULL AND session_id IN ({ph}) ORDER BY ts ASC",
    list(allowed)
).fetchall()
dconn.close()

# Build per-session sorted lists.
hist = {}
all_ts = set()
for sid, ts, eq in rows:
    hist.setdefault(sid, []).append((int(ts), float(eq)))
    all_ts.add(int(ts))
for sid in hist:
    hist[sid].sort()

if not all_ts:
    print("[sync] no flint paper equity rows; snapshot empty")
    con.commit(); con.close()
    raise SystemExit(0)

# Subsample to ~600 points to keep Turso payload small without hurting chart.
ts_sorted = sorted(all_ts)
if len(ts_sorted) > 600:
    step = len(ts_sorted) // 600
    ts_sorted = ts_sorted[::step]

cursors = {sid: 0 for sid in hist}
# Per-session PnL = equity - initial_capital. Subtract the initial up
# front so each session's contribution starts at 0 and the aggregate is
# total firm PnL (no zero-padding cliff, no double-counted baseline
# across restarts).
dconn2 = duckdb.connect(SNAP)
init_caps = dict(dconn2.execute(
    "SELECT session_id, initial_capital FROM paper_sessions"
).fetchall())
dconn2.close()
last_pnl = {sid: 0.0 for sid in hist}  # PnL starts at 0
out = []
from datetime import datetime, timezone
now_iso = datetime.now(timezone.utc).isoformat()
INITIAL_BASELINE = sum(float(init_caps.get(sid, 10000.0) or 10000.0) for sid in hist)
for ts in ts_sorted:
    total_pnl = 0.0
    for sid, h in hist.items():
        cap = float(init_caps.get(sid, 10000.0) or 10000.0)
        while cursors[sid] < len(h) and h[cursors[sid]][0] <= ts:
            last_pnl[sid] = h[cursors[sid]][1] - cap
            cursors[sid] += 1
        total_pnl += last_pnl[sid]
    # Store cumulative equity (= INITIAL_BASELINE + PnL) so existing
    # consumers (_pnl_series subtracts series[0] equity) still produce
    # a clean PnL line.
    out.append((ts, INITIAL_BASELINE + total_pnl, now_iso))

con.executemany(
    "INSERT INTO paper_equity_snapshots (ts, equity, refreshed_at) VALUES (?,?,?)",
    out,
)
con.commit()
print(f"[sync] paper_equity_snapshots: {len(out)} points")

# ---- exposure + unrealized PnL per strategy ----
# Mapped via flint paper_sessions.strategy_name → kubera strategy_name so
# values survive session restarts (e347658a → d459a96c keeps its name).
dconn = duckdb.connect(SNAP)
sess_name = dict(dconn.execute(
    "SELECT session_id, strategy_name FROM paper_sessions"
).fetchall())
by_name = {}
# Keyed by strategy_name → (exposure_usd, unrealized_usd, qty_signed, side)
for sid, side, sz, exp, upnl in dconn.execute(
    "SELECT session_id, side, SUM(size), SUM(ABS(size)*entry_price), SUM(unrealized_pnl) "
    "FROM paper_positions GROUP BY session_id, side"
).fetchall():
    name = sess_name.get(sid)
    if not name: continue
    cur = by_name.get(name, [0.0, 0.0, 0.0, None])
    cur[0] += float(exp or 0)
    cur[1] += float(upnl or 0)
    # signed qty: + for long, - for short. Multiple positions per session
    # in opposite directions cancel into a net.
    signed = float(sz or 0) * (1 if side == 'long' else -1)
    cur[2] += signed
    cur[3] = side  # last-seen side; if multi-leg, see signed qty
    by_name[name] = cur
dconn.close()

for r in con.execute(
    "SELECT strategy_id, strategy_name FROM strategies WHERE strategy_name IS NOT NULL"
).fetchall():
    cur = by_name.get(r[1])
    if cur is None:
        exp, upnl, qty, side = 0.0, 0.0, 0.0, None
    else:
        exp, upnl, qty, side = cur
    con.execute(
        "UPDATE strategies SET exposure_usd=?, unrealized_pnl_usd=?, "
        "  paper_position_size=?, paper_position_side=? "
        "WHERE strategy_id=?",
        (exp, upnl, qty, side, r[0]))
con.commit()
print(f"[sync] exposure/unrealized refreshed for {len(by_name)} strategies")

# ---- lifetime paper aggregates (single source of truth) ----
# For every kubera strategy, compute LIFETIME stats across every flint
# session that shares its strategy_name. Writes paper_pnl_usd (lifetime),
# paper_n_trades, paper_total_return_pct, paper_first_seen_ts,
# paper_max_dd_pct, paper_win_rate, paper_avg_win, paper_avg_loss,
# paper_total_fees. The drawer + paper list both read these directly so
# the two views can never disagree.
dconn = duckdb.connect(SNAP)
sess_by_name = {}
for r in dconn.execute("SELECT session_id, strategy_name, started_at, initial_capital FROM paper_sessions").fetchall():
    sess_by_name.setdefault(r[1], []).append(r)

agg = {}
for name, sessions in sess_by_name.items():
    sids = [s[0] for s in sessions]
    if not sids: continue
    ph = ",".join(["?"]*len(sids))
    trades = dconn.execute(
        f"SELECT pnl, fees FROM paper_trades WHERE session_id IN ({ph})", sids
    ).fetchall()
    n = len(trades)
    pnl  = sum(t[0] for t in trades) if trades else 0.0
    fees = sum(t[1] for t in trades) if trades else 0.0
    wins   = [t[0] for t in trades if t[0] > 0]
    losses = [t[0] for t in trades if t[0] < 0]
    win_rate = (100.0 * len(wins) / n) if n else 0.0
    avg_win  = (sum(wins)/len(wins))     if wins   else 0.0
    avg_loss = (sum(losses)/len(losses)) if losses else 0.0
    initial = float(sessions[0][3]) if sessions else 10000.0
    return_pct = (pnl / initial) * 100.0
    first_ts = int(min(s[2] for s in sessions))
    dd_pct = 0.0
    for sid in sids:
        eq = dconn.execute(
            "SELECT equity FROM paper_equity_history WHERE session_id=? ORDER BY ts", (sid,)
        ).fetchall()
        if not eq: continue
        peak = float(eq[0][0] or 0)
        for (e,) in eq:
            e = float(e or 0)
            if e > peak: peak = e
            if peak > 0 and (peak - e) / peak * 100 > dd_pct:
                dd_pct = (peak - e) / peak * 100
    agg[name] = (pnl, n, return_pct, first_ts, dd_pct,
                 win_rate, avg_win, avg_loss, fees)
dconn.close()

n_lt = 0
for r in con.execute(
    "SELECT strategy_id, strategy_name FROM strategies WHERE strategy_name IS NOT NULL"
).fetchall():
    a = agg.get(r[1])
    if not a: continue
    con.execute(
        "UPDATE strategies SET paper_pnl_usd=?, paper_n_trades=?, "
        "  paper_total_return_pct=?, paper_first_seen_ts=?, "
        "  paper_max_dd_pct=?, paper_win_rate=?, paper_avg_win=?, "
        "  paper_avg_loss=?, paper_total_fees=?, "
        "  paper_pnl_baseline_usd=0 "
        "WHERE strategy_id=?",
        (*a, r[0]))
    n_lt += 1
con.commit()
print(f"[sync] lifetime aggregates refreshed for {n_lt} strategies")

con.close()
PY

# Re-dump as portable SQL (no unistr, no PRAGMA) — libSQL compatible.
"$PYTHON" - <<PY
import sqlite3
conn = sqlite3.connect("$LEDGER")
conn.row_factory = sqlite3.Row
out = open("$DUMP", "w")
out.write("PRAGMA foreign_keys=OFF;\nBEGIN;\n")
out.write("-- wipe so a full reload matches local source of truth\n")
tables = [r[0] for r in conn.execute(
    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
for t in tables:
    out.write(f"DROP TABLE IF EXISTS {t};\n")
for t in tables:
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()[0]
    if sql: out.write(sql + ";\n")
for r in conn.execute("SELECT sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"):
    out.write(r[0] + ";\n")
def lit(v):
    if v is None: return "NULL"
    if isinstance(v, (int, float)): return str(v)
    if isinstance(v, bytes): return f"X'{v.hex()}'"
    s = str(v).replace("'", "''")
    return f"'{s}'"
for t in tables:
    cols = [c[1] for c in conn.execute(f"PRAGMA table_info({t})")]
    for r in conn.execute(f"SELECT {','.join(cols)} FROM {t}"):
        vals = ",".join(lit(r[i]) for i in range(len(cols)))
        out.write(f"INSERT INTO {t} ({','.join(cols)}) VALUES ({vals});\n")
out.write("COMMIT;\n")
out.close()
PY

bytes=$(wc -c < "$DUMP" | tr -d ' ')
echo "[sync] dump=${bytes}B → push to Turso DB '$DB_NAME'"

"$TURSO" db shell "$DB_NAME" < "$DUMP"

echo "[sync] $(date -u +%FT%TZ) ok"
