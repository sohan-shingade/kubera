"""
kub CLI: the toolbox Claude Code subagents operate via bash tool calls.

All agent actions go through here. Nothing in this codebase hits api.anthropic.com.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from orchestrator import (
    register_agent,
    submit_signal,
    reject_signal,
    _transition_signal,
    _now,
    _gen_id,
)
from orchestrator.ledger import init_ledger, ledger, LEDGER_PATH

FIRM_ROOT = ROOT / "firm"


def _ok(msg): print(f"OK: {msg}")
def _err(msg, code=1): print(f"ERROR: {msg}", file=sys.stderr); sys.exit(code)


def _load_json(path):
    p = Path(path)
    if not p.exists(): _err(f"File not found: {path}")
    with open(p) as f: return json.load(f)


# ---- agent ----
def cmd_init(args):
    init_ledger()
    _ok(f"Ledger initialized at {LEDGER_PATH}")


def cmd_agent_register(args):
    register_agent(
        agent_id=args.agent_id, role=args.role,
        daily_token_budget=args.token_budget, daily_signal_quota=args.signal_quota,
    )
    _ok(f"Registered {args.agent_id} as {args.role}")


def cmd_agent_list(args):
    with ledger() as conn:
        rows = conn.execute(
            "SELECT agent_id, role, daily_token_budget, daily_signal_quota, active FROM agents ORDER BY role, agent_id"
        ).fetchall()
    if not rows:
        print("(no agents)"); return
    print(f"{'agent_id':<28} {'role':<12} {'budget':>10} {'quota':>8} {'active':>7}")
    for r in rows:
        print(f"{r['agent_id']:<28} {r['role']:<12} {r['daily_token_budget']:>10} "
              f"{str(r['daily_signal_quota'] or '-'):>8} {r['active']:>7}")


# ---- signal ----
def cmd_signal_submit(args):
    signal = _load_json(args.path)
    accepted, sig_id, failures = submit_signal(signal)
    print(f"signal_id: {sig_id}")
    if accepted:
        _ok(f"Signal {sig_id} passed structural checks, status=under_review")
    else:
        print(f"REJECTED ({len(failures)} failure(s)):")
        for f in failures:
            print(f"  [{f.category}] {f.message}")
            if f.suggested_fix: print(f"    fix: {f.suggested_fix}")
        sys.exit(2)


def cmd_signal_list(args):
    with ledger() as conn:
        q = "SELECT signal_id, researcher_id, asset_class, status, created_at FROM signals"
        params = []
        if args.status:
            q += " WHERE status = ?"; params.append(args.status)
        q += " ORDER BY created_at DESC"
        rows = conn.execute(q, params).fetchall()
    if not rows:
        print("(no signals)"); return
    print(f"{'signal_id':<20} {'status':<18} {'asset':<15} {'researcher':<22} created_at")
    for r in rows:
        print(f"{r['signal_id']:<20} {r['status']:<18} {r['asset_class']:<15} "
              f"{r['researcher_id']:<22} {r['created_at']}")


def cmd_signal_show(args):
    with ledger() as conn:
        row = conn.execute(
            "SELECT artifact_path, status FROM signals WHERE signal_id = ?", (args.signal_id,)
        ).fetchone()
    if not row: _err(f"Signal {args.signal_id} not found")
    path = Path(row["artifact_path"])
    if not path.exists():
        archived = FIRM_ROOT / "archive" / args.signal_id / "signal.json"
        if archived.exists(): path = archived
        else: _err(f"Artifact missing: {row['artifact_path']}")
    with open(path) as f: print(f.read())


def cmd_signal_approve(args):
    with ledger() as conn:
        row = conn.execute(
            "SELECT status FROM signals WHERE signal_id = ?", (args.signal_id,)
        ).fetchone()
    if not row: _err(f"Signal {args.signal_id} not found")
    if row["status"] != "under_review":
        _err(f"Signal is '{row['status']}', must be 'under_review'")
    _transition_signal(
        args.signal_id, from_status="under_review", to_status="approved",
        actor=args.qsd_id, reasoning=args.reasoning,
    )
    _ok(f"Signal {args.signal_id} approved by {args.qsd_id}")


def cmd_signal_reject(args):
    reject_signal(
        signal_id=args.signal_id, rejected_by=args.rejected_by,
        stage=args.stage, category=args.category,
        reasoning=args.reasoning, suggested_fix=args.suggested_fix,
    )
    _ok(f"Signal {args.signal_id} rejected")


# ---- strategy ----
def cmd_strategy_list(args):
    with ledger() as conn:
        q = """SELECT strategy_id, parent_signal_id, stage, oos_sharpe, paper_sharpe,
                      paper_days_completed, paper_pnl_usd FROM strategies"""
        params = []
        if args.stage:
            q += " WHERE stage = ?"; params.append(args.stage)
        q += " ORDER BY created_at DESC"
        rows = conn.execute(q, params).fetchall()
    if not rows:
        print("(no strategies)"); return
    print(f"{'strategy_id':<22} {'stage':<22} {'oos':>6} {'paper_sh':>10} {'days':>5} {'pnl_usd':>10}")
    for r in rows:
        oos = f"{r['oos_sharpe']:.2f}" if r['oos_sharpe'] is not None else "-"
        psh = f"{r['paper_sharpe']:.2f}" if r['paper_sharpe'] is not None else "-"
        pnl = f"{r['paper_pnl_usd']:.0f}" if r['paper_pnl_usd'] is not None else "-"
        days = r['paper_days_completed'] or 0
        print(f"{r['strategy_id']:<22} {r['stage']:<22} {oos:>6} {psh:>10} {days:>5} {pnl:>10}")


def cmd_strategy_show(args):
    with ledger() as conn:
        row = conn.execute(
            "SELECT artifact_path FROM strategies WHERE strategy_id = ?", (args.strategy_id,)
        ).fetchone()
    if not row: _err(f"Strategy {args.strategy_id} not found")
    with open(row["artifact_path"]) as f: print(f.read())


# ---- operator: strategy lifecycle overrides ----

def _log_operator_event(conn, type_: str, target: str, payload: dict) -> None:
    """Write an events_log row with actor='operator'."""
    import json as _json
    conn.execute(
        "INSERT INTO events_log (at, actor, type, target, payload) VALUES (?, ?, ?, ?, ?)",
        (_now(), "operator", type_, target, _json.dumps(payload)),
    )


def cmd_strategy_pause(args):
    with ledger() as conn:
        row = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?", (args.strategy_id,)
        ).fetchone()
        if not row:
            _err(f"Strategy {args.strategy_id} not found")
        conn.execute(
            "UPDATE strategies SET stage = 'paused' WHERE strategy_id = ?",
            (args.strategy_id,),
        )
        _log_operator_event(conn, "strategy_paused", args.strategy_id,
                            {"from_stage": row["stage"]})
    _ok(f"Strategy {args.strategy_id} paused (was {row['stage']})")


def cmd_strategy_reduce(args):
    with ledger() as conn:
        row = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?", (args.strategy_id,)
        ).fetchone()
        if not row:
            _err(f"Strategy {args.strategy_id} not found")
        _log_operator_event(conn, "strategy_reduce_50", args.strategy_id,
                            {"from_stage": row["stage"], "action": "reduce_50"})
    _ok(f"Strategy {args.strategy_id}: reduce_50 action logged (stage unchanged, execution deferred to risk engine)")


def cmd_strategy_retire(args):
    with ledger() as conn:
        row = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?", (args.strategy_id,)
        ).fetchone()
        if not row:
            _err(f"Strategy {args.strategy_id} not found")
        conn.execute(
            "UPDATE strategies SET stage = 'killed' WHERE strategy_id = ?",
            (args.strategy_id,),
        )
        _log_operator_event(conn, "strategy_retired", args.strategy_id,
                            {"from_stage": row["stage"]})
    _ok(f"Strategy {args.strategy_id} retired/killed (was {row['stage']})")


# ---- operator: allocation adjust ----

def cmd_allocation_adjust(args):
    new_pct = args.pct
    if new_pct < 0 or new_pct > 100:
        _err(f"pct must be in [0, 100], got {new_pct}")

    with ledger() as conn:
        existing = conn.execute(
            "SELECT target_pct FROM capital_allocation WHERE strategy_id = ?",
            (args.strategy_id,),
        ).fetchone()
        if not existing:
            _err(f"No capital_allocation row for strategy {args.strategy_id}")

        old_pct = float(existing["target_pct"])

        # Σ invariant: sum of all live target_pcts, minus old for this strategy,
        # plus new must not exceed 100%.
        others_sum = conn.execute(
            "SELECT COALESCE(SUM(target_pct), 0.0) FROM capital_allocation "
            "WHERE strategy_id != ?",
            (args.strategy_id,),
        ).fetchone()[0]
        if others_sum + new_pct > 100.0 + 1e-9:
            _err(
                f"Σ target_pct would be {others_sum + new_pct:.2f}% > 100% — rejected",
                code=1,
            )

        conn.execute(
            "UPDATE capital_allocation SET target_pct = ?, updated_at = ? "
            "WHERE strategy_id = ?",
            (new_pct, _now(), args.strategy_id),
        )
        _log_operator_event(conn, "allocation_adjusted", args.strategy_id,
                            {"old_pct": old_pct, "new_pct": new_pct})
    _ok(f"Allocation for {args.strategy_id}: {old_pct:.2f}% → {new_pct:.2f}%")


# ---- operator: gauntlet threshold override ----
# Friendly-name -> canonical limit_id mapping (single source: gates.py canonical ids).
# Gates.py reads these exact limit_ids from risk_limits; writing any other id is a no-op.
# correlation_gate and strategy_max_drawdown are seeded by orchestrator.seeds (not
# gauntlet-owned), but operator-tunable via the same mechanism.
_GAUNTLET_FRIENDLY_TO_CANONICAL = {
    "oos_sharpe":     "gauntlet_oos_sharpe_min",
    "mc_p":           "gauntlet_mc_p_max",
    "cost_multiplier":"gauntlet_cost_multiplier",
    "dsr_p":          "gauntlet_dsr_p_max",
    "profit_factor":  "gauntlet_pf_min",
    "regime":         "gauntlet_regime_min_frac",
    "stationarity_p": "gauntlet_stationarity_p_max",
    "complexity":     "gauntlet_complexity_max_nodes",
    "correlation":    "correlation_gate",
    "max_drawdown":   "strategy_max_drawdown",
}


def cmd_gauntlet_threshold(args):
    try:
        value = float(args.value)
    except ValueError:
        _err(f"value must be numeric, got {args.value!r}")

    if args.test not in _GAUNTLET_FRIENDLY_TO_CANONICAL:
        valid = ", ".join(sorted(_GAUNTLET_FRIENDLY_TO_CANONICAL))
        _err(
            f"Unknown test name {args.test!r}. "
            f"Valid names: {valid}",
            code=2,
        )

    limit_id = _GAUNTLET_FRIENDLY_TO_CANONICAL[args.test]
    with ledger() as conn:
        conn.execute(
            """
            INSERT INTO risk_limits (limit_id, scope, metric, threshold, action, recovery, enabled)
            VALUES (?, 'gauntlet', ?, ?, 'operator_override', 'operator_revert', 1)
            ON CONFLICT(limit_id) DO UPDATE SET
                threshold = excluded.threshold,
                scope = 'gauntlet',
                enabled = 1
            """,
            (limit_id, args.test, value),
        )
        _log_operator_event(conn, "gauntlet_threshold_override", limit_id,
                            {"test": args.test, "value": value})
    _ok(f"Gauntlet threshold {args.test} = {value} (risk_limits.{limit_id})")


# ---- operator: halt / resume ----

def cmd_halt(args):
    halt_file = FIRM_ROOT / "HALT"
    halt_file.parent.mkdir(parents=True, exist_ok=True)
    halt_file.touch()
    with ledger() as conn:
        _log_operator_event(conn, "operator_halt", "system",
                            {"halt_file": str(halt_file)})
    _ok(f"HALT file created at {halt_file}")


def cmd_resume(args):
    halt_file = FIRM_ROOT / "HALT"
    if halt_file.exists():
        halt_file.unlink()
    with ledger() as conn:
        _log_operator_event(conn, "operator_resume", "system",
                            {"halt_file": str(halt_file)})
    _ok(f"HALT file removed ({halt_file}) — scheduler will resume on next tick")


# ---- human signoff (the one gate agents cannot pass) ----
def cmd_human_approve_live(args):
    """Promote live_pending_signoff -> live_real. Human-only."""
    with ledger() as conn:
        cur = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?", (args.strategy_id,)
        ).fetchone()
        if not cur: _err(f"Strategy {args.strategy_id} not found")
        if cur["stage"] != "live_pending_signoff":
            _err(f"Strategy in stage '{cur['stage']}', not 'live_pending_signoff'")
        conn.execute(
            """UPDATE strategies SET stage = 'live_real',
               human_signed_off_by = ?, human_signed_off_at = ?, stage_entered_at = ?
               WHERE strategy_id = ?""",
            (args.name, _now(), _now(), args.strategy_id),
        )
        conn.execute(
            """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
               VALUES ('strategy', ?, 'live_pending_signoff', 'live_real', ?, ?, ?)""",
            (args.strategy_id, f"human:{args.name}", _now(), args.notes),
        )
    _ok(f"Strategy {args.strategy_id} promoted to LIVE_REAL by {args.name}")


# ---- research (mode allocation weights) ----

def cmd_research_weights(args):
    """Show research_allocation weights, or operator-recompute them (M17:
    operator-only; recompute is never on a dispatch path)."""
    from research import mode_select
    with ledger() as conn:
        if args.recompute:
            weights = mode_select.recompute_weights(conn)
            _ok("research_allocation weights recomputed (allocation_updated logged)")
            for mode in sorted(weights):
                print(f"  {mode:<16} {weights[mode]:.4f}")
            return
        rows = conn.execute(
            "SELECT mode, weight, yield_30d, attempts_30d FROM research_allocation "
            "ORDER BY mode"
        ).fetchall()
    if not rows:
        print("(no research_allocation rows)"); return
    print(f"{'mode':<16} {'weight':>8} {'yield_30d':>10} {'attempts_30d':>13}")
    for r in rows:
        y = f"{r['yield_30d']:.3f}" if r['yield_30d'] is not None else "-"
        a = r['attempts_30d'] if r['attempts_30d'] is not None else "-"
        print(f"{r['mode']:<16} {r['weight']:>8.4f} {y:>10} {str(a):>13}")


# ---- paper (per-strategy track record + ramp eligibility) ----

def cmd_paper_status(args):
    """Per-strategy paper track record + §4 ramp signoff-eligibility."""
    from paper.engine import ramp_signoff_eligible
    with ledger() as conn:
        rows = conn.execute(
            "SELECT s.strategy_id, s.stage, s.paper_sharpe, s.paper_days_completed, "
            "s.paper_pnl_usd, COALESCE(ca.trade_count, "
            "(SELECT COUNT(*) FROM paper_fills pf WHERE pf.strategy_id = s.strategy_id)) "
            "AS n_trades "
            "FROM strategies s "
            "LEFT JOIN capital_allocation ca ON ca.strategy_id = s.strategy_id "
            "WHERE s.stage IN ('paper_trading', 'live_simulated', "
            "'live_pending_signoff') "
            "ORDER BY s.created_at DESC"
        ).fetchall()
    if not rows:
        print("(no paper strategies)"); return
    print(f"{'strategy_id':<22} {'stage':<22} {'paper_sh':>9} {'days':>5} "
          f"{'trades':>7} {'pnl_usd':>10} {'ramp':>14}")
    for r in rows:
        days = float(r["paper_days_completed"] or 0)
        n_trades = int(r["n_trades"] or 0)
        sharpe = float(r["paper_sharpe"]) if r["paper_sharpe"] is not None else 0.0
        gate = ramp_signoff_eligible(days=days, n_trades=n_trades, paper_sharpe=sharpe)
        ramp = "eligible" if gate.eligible else "not-eligible"
        psh = f"{sharpe:.2f}" if r["paper_sharpe"] is not None else "-"
        pnl = f"{r['paper_pnl_usd']:.0f}" if r["paper_pnl_usd"] is not None else "-"
        print(f"{r['strategy_id']:<22} {r['stage']:<22} {psh:>9} {int(days):>5} "
              f"{n_trades:>7} {pnl:>10} {ramp:>14}")


# ---- strategy signoff (HUMAN paper -> live gate) ----

def cmd_strategy_signoff(args):
    """The human paper->live gate. Refuses unless the strategy is
    §4-ramp signoff-eligible (30 days AND 30+ trades AND paper Sharpe > 0.8).
    On success records signoff_by + promoted_at and updates capital_allocation.
    """
    from paper.engine import ramp_signoff_eligible
    from tests.bench_seeded.harness import live_promotion_allowed
    with ledger() as conn:
        strat = conn.execute(
            "SELECT stage, paper_sharpe, paper_days_completed FROM strategies "
            "WHERE strategy_id = ?", (args.strategy_id,)
        ).fetchone()
        if not strat:
            _err(f"Strategy {args.strategy_id} not found")
        if strat["stage"] != "live_pending_signoff":
            _err(
                f"Strategy {args.strategy_id} is in stage '{strat['stage']}', "
                f"must be 'live_pending_signoff'",
                code=2,
            )

        alloc = conn.execute(
            "SELECT trade_count, target_pct FROM capital_allocation "
            "WHERE strategy_id = ?",
            (args.strategy_id,),
        ).fetchone()
        if alloc is not None and alloc["trade_count"] is not None:
            n_trades = int(alloc["trade_count"])
        else:
            n_trades = conn.execute(
                "SELECT COUNT(*) FROM paper_fills WHERE strategy_id = ?",
                (args.strategy_id,),
            ).fetchone()[0]

        days = float(strat["paper_days_completed"] or 0)
        sharpe = float(strat["paper_sharpe"]) if strat["paper_sharpe"] is not None else 0.0
        gate = ramp_signoff_eligible(days=days, n_trades=n_trades, paper_sharpe=sharpe)
        if not gate.eligible:
            _err(
                f"Strategy {args.strategy_id} is NOT signoff-eligible "
                f"(days_ok={gate.days_ok} trades_ok={gate.trades_ok} "
                f"sharpe_ok={gate.sharpe_ok}; have days={days:.0f} "
                f"trades={n_trades} sharpe={sharpe:.2f}). Refusing.",
                code=2,
            )

        # E7 / §4 acceptance gate: the code reviewer's seeded-bug detection rate
        # must be >= 8/10 (and the bench must have been run) before ANY paper->live
        # promotion. Below the gate the reviewer is unreliable; block.
        allowed, reason = live_promotion_allowed(conn)
        if not allowed:
            _err(
                f"Strategy {args.strategy_id} blocked at the code-reviewer "
                f"acceptance gate: {reason}",
                code=2,
            )

        # §4 invariant: Σ target_pct of LIVE strategies ≤ 100%, enforced on
        # EVERY promotion. Flipping this paper row to status='live' must not
        # push the live sum over 100% (the row RETAINS its pre-existing
        # target_pct). Mirror risk/allocator.py._sum_live_target_pct (WHERE
        # status='live'), excluding this strategy, plus the target_pct it
        # will carry.
        this_target_pct = (
            float(alloc["target_pct"])
            if alloc is not None and alloc["target_pct"] is not None
            else 0.0
        )
        live_sum_others = conn.execute(
            "SELECT COALESCE(SUM(target_pct), 0.0) FROM capital_allocation "
            "WHERE status = 'live' AND strategy_id != ?",
            (args.strategy_id,),
        ).fetchone()[0]
        if live_sum_others + this_target_pct > 100.0 + 1e-9:
            _err(
                f"Strategy {args.strategy_id} signoff would push Σ live "
                f"target_pct to {live_sum_others + this_target_pct:.2f}% "
                f"> 100% — rejected (§4 invariant).",
                code=2,
            )

        now = _now()
        if alloc is None:
            conn.execute(
                "INSERT INTO capital_allocation (strategy_id, stage, status, "
                "signoff_by, promoted_at, updated_at) VALUES (?, ?, 'live', ?, ?, ?)",
                (args.strategy_id, strat["stage"], args.name, now, now),
            )
        else:
            conn.execute(
                "UPDATE capital_allocation SET signoff_by = ?, promoted_at = ?, "
                "status = 'live', updated_at = ? WHERE strategy_id = ?",
                (args.name, now, now, args.strategy_id),
            )
        conn.execute(
            "UPDATE strategies SET stage = 'live_real', stage_entered_at = ? "
            "WHERE strategy_id = ?",
            (now, args.strategy_id),
        )
        conn.execute(
            """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
               VALUES ('strategy', ?, 'live_pending_signoff', 'live_real', ?, ?, ?)""",
            (args.strategy_id, f"human:{args.name}", now, args.name),
        )
        _log_operator_event(conn, "strategy_signoff", args.strategy_id,
                            {"signoff_by": args.name, "days": days,
                             "n_trades": n_trades, "paper_sharpe": sharpe})
    _ok(f"Strategy {args.strategy_id} signed off by {args.name} (paper -> live)")


# ---- market (flow #6: kub market add) ----

def cmd_market_add(args):
    """flow #6 (KUBERA_V2_DESIGN.md §10c): `kub market add DOGE-PERP` —
    backfill HL candles+funding via datax (P0.8), register data_catalog +
    listings (PIT, §1), refresh the researcher prompt's generated HL-data
    inventory block. Idempotent: re-adding an already-added market updates
    the catalog rows in place rather than duplicating them.
    """
    from datetime import datetime, timezone
    from datax import backfill as datax_backfill, store as datax_store
    from datax.catalog import ensure_schema, register_dataset, register_listing
    from scripts import gen_data_inventory

    market = args.market.upper()
    if not market.endswith("-PERP"):
        _err(f"Market must be a *-PERP symbol, e.g. DOGE-PERP (got {market!r})")
    coin = market[: -len("-PERP")]

    def _iso(ms):
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()

    db_path = args.db if args.db is not None else datax_store.MARKET_DATA_PATH
    md_conn = datax_store.connect(db_path)
    datax_store.init_schema(md_conn)
    datax_backfill.run_backfill(md_conn, coins=[coin], do_candles=True, do_funding=True)

    candle_row = md_conn.execute(
        "SELECT COUNT(*) n, MIN(t_open) mn, MAX(t_open) mx FROM candles "
        "WHERE coin = ? AND interval = '1h'",
        (coin,),
    ).fetchone()
    if not candle_row or candle_row["n"] == 0:
        md_conn.close()
        _err(f"Backfill produced zero candle rows for {market} — aborting catalog registration")

    funding_row = md_conn.execute(
        "SELECT COUNT(*) n, MIN(time) mn, MAX(time) mx FROM funding WHERE coin = ?",
        (coin,),
    ).fetchone()

    with ledger() as conn:
        ensure_schema(conn)
        register_dataset(
            conn,
            dataset_id=f"hl_candles_{coin.lower()}_1h",
            name=f"hl_{coin.lower()}_1h",
            description=f"Hyperliquid-native 1h candles for {market} (backtest fills)",
            source="hyperliquid", asset_class="crypto_perp", frequency="1h",
            start_date=_iso(candle_row["mn"]), end_date=_iso(candle_row["mx"]),
            update_schedule="manual", duckdb_table="candles",
            schema=json.dumps(["coin", "interval", "t_open", "open", "high",
                               "low", "close", "volume", "trade_count"]),
            row_count=candle_row["n"],
        )
        n_funding = funding_row["n"] if funding_row else 0
        if n_funding > 0:
            register_dataset(
                conn,
                dataset_id=f"hl_funding_{coin.lower()}",
                name=f"hl_{coin.lower()}_funding",
                description=f"Hyperliquid hourly funding for {market}",
                source="hyperliquid", asset_class="crypto_perp", frequency="1h",
                start_date=_iso(funding_row["mn"]), end_date=_iso(funding_row["mx"]),
                update_schedule="manual", duckdb_table="funding",
                schema=json.dumps(["coin", "time", "funding_rate", "premium"]),
                row_count=n_funding,
            )
        register_listing(conn, market=market, venue="hyperliquid",
                         listed_at=_iso(candle_row["mn"]))
        _log_operator_event(conn, "market_added", market,
                            {"coin": coin, "candle_rows": candle_row["n"],
                             "funding_rows": n_funding})

    gen_data_inventory.regenerate(md_conn)
    md_conn.close()

    _ok(f"Market {market} added: {candle_row['n']} candle rows, "
        f"{n_funding} funding rows, catalog+listings registered, prompt inventory refreshed")


# ---- lessons ----

def cmd_lessons(args):
    with ledger() as conn:
        q = ("SELECT lesson_id, lesson_type, title, importance, half_life_days "
             "FROM lessons")
        params = []
        if args.type:
            q += " WHERE lesson_type = ?"; params.append(args.type)
        q += " ORDER BY importance DESC, created_at DESC"
        rows = conn.execute(q, params).fetchall()
    if not rows:
        print("(no lessons)"); return
    print(f"{'lesson_id':<14} {'type':<22} {'imp':>5} {'half_life':>10}  title")
    for r in rows:
        print(f"{r['lesson_id']:<14} {r['lesson_type']:<22} "
              f"{r['importance']:>5.1f} {r['half_life_days']:>10}  "
              f"{(r['title'] or '')[:60]}")


# ---- ledger ----
def cmd_ledger_stats(args):
    with ledger() as conn:
        print("=== Signals by status ===")
        for r in conn.execute("SELECT status, COUNT(*) as c FROM signals GROUP BY status"):
            print(f"  {r['status']}: {r['c']}")
        print("\n=== Strategies by stage ===")
        for r in conn.execute("SELECT stage, COUNT(*) as c FROM strategies GROUP BY stage"):
            print(f"  {r['stage']}: {r['c']}")
        print("\n=== Rejections by category ===")
        for r in conn.execute(
            "SELECT category, COUNT(*) as c FROM rejections GROUP BY category ORDER BY c DESC"
        ):
            print(f"  {r['category']}: {r['c']}")
        print("\n=== Recent sessions ===")
        for r in conn.execute(
            "SELECT role, COUNT(*) as c, SUM(tokens_used) as tok FROM sessions GROUP BY role"
        ):
            print(f"  {r['role']}: {r['c']} sessions, {r['tok'] or 0} tokens")


def cmd_ledger_transitions(args):
    with ledger() as conn:
        q = "SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning FROM transitions"
        params = []
        if args.since:
            q += " WHERE occurred_at >= ?"; params.append(args.since)
        q += " ORDER BY transition_id DESC LIMIT ?"
        params.append(args.limit)
        for r in conn.execute(q, params):
            print(f"[{r['occurred_at']}] {r['entity_type']} {r['entity_id']}: "
                  f"{r['from_status']} -> {r['to_status']} by {r['actor']}")
            if r['reasoning']:
                print(f"    {r['reasoning'][:120]}")


# ---- parser ----
def build_parser():
    p = argparse.ArgumentParser(prog="kub", description="Kubera CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init").set_defaults(func=cmd_init)

    pa = sub.add_parser("agent")
    pas = pa.add_subparsers(dest="subcmd", required=True)
    pr = pas.add_parser("register")
    pr.add_argument("agent_id"); pr.add_argument("role", choices=["researcher", "qsd", "tech", "qt", "risk"])
    pr.add_argument("--token-budget", type=int, default=500_000)
    pr.add_argument("--signal-quota", type=int, default=None)
    pr.set_defaults(func=cmd_agent_register)
    pas.add_parser("list").set_defaults(func=cmd_agent_list)

    ps = sub.add_parser("signal")
    pss = ps.add_subparsers(dest="subcmd", required=True)
    psub = pss.add_parser("submit"); psub.add_argument("path"); psub.set_defaults(func=cmd_signal_submit)
    plist = pss.add_parser("list"); plist.add_argument("--status"); plist.set_defaults(func=cmd_signal_list)
    psh = pss.add_parser("show"); psh.add_argument("signal_id"); psh.set_defaults(func=cmd_signal_show)
    pap = pss.add_parser("approve"); pap.add_argument("signal_id")
    pap.add_argument("--qsd-id", required=True); pap.add_argument("--reasoning", required=True)
    pap.set_defaults(func=cmd_signal_approve)
    prj = pss.add_parser("reject"); prj.add_argument("signal_id")
    prj.add_argument("--rejected-by", required=True); prj.add_argument("--stage", default="qsd_judgmental")
    prj.add_argument("--category", required=True); prj.add_argument("--reasoning", required=True)
    prj.add_argument("--suggested-fix", default=None)
    prj.set_defaults(func=cmd_signal_reject)

    pst = sub.add_parser("strategy")
    psts = pst.add_subparsers(dest="subcmd", required=True)
    pstl = psts.add_parser("list"); pstl.add_argument("--stage"); pstl.set_defaults(func=cmd_strategy_list)
    pstsh = psts.add_parser("show"); pstsh.add_argument("strategy_id"); pstsh.set_defaults(func=cmd_strategy_show)
    # operator overrides
    pstpause = psts.add_parser("pause"); pstpause.add_argument("strategy_id")
    pstpause.set_defaults(func=cmd_strategy_pause)
    pstreduce = psts.add_parser("reduce"); pstreduce.add_argument("strategy_id")
    pstreduce.set_defaults(func=cmd_strategy_reduce)
    pstretire = psts.add_parser("retire"); pstretire.add_argument("strategy_id")
    pstretire.set_defaults(func=cmd_strategy_retire)
    # human paper -> live signoff gate
    pstsign = psts.add_parser("signoff"); pstsign.add_argument("strategy_id")
    pstsign.add_argument("--name", required=True,
                         help="human signer (recorded as signoff_by)")
    pstsign.set_defaults(func=cmd_strategy_signoff)

    # allocation adjust
    palloc = sub.add_parser("allocation")
    pallocs = palloc.add_subparsers(dest="subcmd", required=True)
    padj = pallocs.add_parser("adjust")
    padj.add_argument("strategy_id")
    padj.add_argument("pct", type=float)
    padj.set_defaults(func=cmd_allocation_adjust)

    # gauntlet threshold
    pgaunt = sub.add_parser("gauntlet")
    pgaunts = pgaunt.add_subparsers(dest="subcmd", required=True)
    pthr = pgaunts.add_parser("threshold")
    pthr.add_argument("test")
    pthr.add_argument("value")
    pthr.set_defaults(func=cmd_gauntlet_threshold)

    # halt / resume
    sub.add_parser("halt").set_defaults(func=cmd_halt)
    sub.add_parser("resume").set_defaults(func=cmd_resume)

    phal = sub.add_parser("human-approve-live")
    phal.add_argument("strategy_id"); phal.add_argument("--name", required=True)
    phal.add_argument("--notes", required=True)
    phal.set_defaults(func=cmd_human_approve_live)

    # research weights (show / operator recompute)
    presearch = sub.add_parser("research")
    presearchs = presearch.add_subparsers(dest="subcmd", required=True)
    pweights = presearchs.add_parser("weights")
    pweights.add_argument("--recompute", action="store_true",
                          help="operator-only monthly recompute (M17)")
    pweights.set_defaults(func=cmd_research_weights)

    # paper status
    ppaper = sub.add_parser("paper")
    ppapers = ppaper.add_subparsers(dest="subcmd", required=True)
    ppapers.add_parser("status").set_defaults(func=cmd_paper_status)

    # market add (flow #6)
    pmkt = sub.add_parser("market")
    pmkts = pmkt.add_subparsers(dest="subcmd", required=True)
    pmktadd = pmkts.add_parser("add")
    pmktadd.add_argument("market", help="e.g. DOGE-PERP")
    pmktadd.add_argument("--db", type=Path, default=None,
                         help="market_data.db path override (default: firm/market_data.db)")
    pmktadd.set_defaults(func=cmd_market_add)

    # lessons
    plessons = sub.add_parser("lessons")
    plessons.add_argument("--type", default=None)
    plessons.set_defaults(func=cmd_lessons)

    pl = sub.add_parser("ledger")
    pls = pl.add_subparsers(dest="subcmd", required=True)
    pls.add_parser("stats").set_defaults(func=cmd_ledger_stats)
    plt = pls.add_parser("transitions"); plt.add_argument("--since"); plt.add_argument("--limit", type=int, default=50)
    plt.set_defaults(func=cmd_ledger_transitions)

    return p


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
