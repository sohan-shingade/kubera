#!/bin/bash
# Sync local firm/ledger.db → Turso kubera-ledger.
# Wipes the remote DB and reuploads — small data volumes (~1MB), so a full
# rewrite is simpler than tracking deltas. Runs from launchd every 2hrs.
#
# Logs to /tmp/kubera-sync.log (last run only).
#
# Manual run: bash scripts/sync_ledger_to_turso.sh

set -eu

LEDGER="/Users/sohan/Documents/kubera_dev/kubera-dashboard/firm/ledger.db"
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
