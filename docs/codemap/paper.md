# codemap: paper/
generated from eed35fe by scripts/codemap.py — regen after merges; if HEAD has moved far past this hash, regenerate before trusting.

## paper/__init__.py
> Kubera v2 Phase 2 paper trading (forward-sim) layer (KUBERA_V2_DESIGN.md §4).

## paper/engine.py
> paper.engine — paper trading forward-sim engine (KUBERA_V2_DESIGN.md §4).
imports: execution, execution.hl_client, execution.order_machine, execution.risk_wiring, gauntlet, risk
- `class PaperFillSource(abc.ABC)` — Seam between the paper loop and the fill mechanism (§4).
    - `def simulate(self, positions, *, conn, execution_style, as_of=None) -> 'PaperSimResult'`
- `class PaperSimResult()` — Per-bar forward-sim output for one strategy run.
- `class SimFillSource(PaperFillSource)` — Forward-simulates fills against a market_data feed using the Phase-1
    - `def __init__(self, *, closes, funding=None, half_spread_bps=0.0, impact_bps=0.0)`
    - `def simulate(self, positions, *, conn, execution_style, as_of=None) -> PaperSimResult`
- `class TestnetCredentialsMissing(RuntimeError)` — No operator testnet credentials — TestnetFillSource refuses to
- `class TestnetFillSource(PaperFillSource)` — Real HL TESTNET order placement behind the PaperFillSource seam
    - `def __init__(self, *, strategy_id, capital_usd, price_lookup=None, sub_account=None, private_key=None, base_url=None, env=None)`
    - `def simulate(self, positions, *, conn, execution_style, as_of=None) -> PaperSimResult`
- `def _utcnow_iso() -> str`
- `def _ms_to_iso(ms) -> str`
- `def run_paper_tick(conn, *, strategy_id, positions, fill_source, execution_style, initial_capital_usd, as_of=None) -> PaperSimResult` — Run one paper forward-sim pass for `strategy_id` and persist results.
- `class RampGate()` — Result of the §4 paper ramp gate. `eligible` is signoff-ELIGIBLE, NOT
- `def ramp_signoff_eligible(*, days, n_trades, paper_sharpe) -> RampGate` — §4 Capital Ramp: signoff-eligible iff 30 days AND 30+ trades AND
- `class ConsistencyCheck()` — Paper-to-live consistency check (§4 table). In sim these are trivially
- `def consistency_check(*, slippage_ratio, fill_rate, funding_drag_pct, latency_s) -> ConsistencyCheck` — §4 Paper-to-Live Consistency Check.
- `class L2MonitorSnapshot()` — What the paper engine feeds into the Risk Engine L2 monitors.
- `def feed_l2_monitors(conn, *, strategy_id, start_ts) -> L2MonitorSnapshot` — Feed the persisted paper equity/funding into the L2 monitors.
