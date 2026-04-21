# Flint ↔ Kubera integration brief

You are building the bridge between Kubera (a multi-agent quant pipeline) and Flint (this repo). Read this document fully before writing code.

## Context

Kubera is a separate codebase at `github.com/sohan-shingade/kubera` (or wherever So put it locally). It runs an autonomous research-to-production pipeline:

Researcher → QSD → Tech → (backtested) → auto-promoter → paper_trading → live_simulated → live_pending_signoff → [human signoff] → live_real

Your job is to build `orchestrator/flint_bridge.py` (in the Kubera repo, but you'll probably also need to read Flint to know what you're calling). The bridge is how Kubera turns a JSON strategy artifact into a running Flint strategy.

## Non-goals

- **Do NOT modify Flint itself.** If Flint's API is awkward for Kubera's needs, document it in the bridge's docstring and adapt. Flint is So's production framework; don't reshape it to match a POC.
- **Do NOT implement live trading.** Flint is backtest + paper only today. Leave a clearly-marked stub for `deploy_live()` that raises `NotImplementedError("awaiting Flint live execution")`. Future-you or So will fill it in when Flint's live path ships.
- **Do NOT call the Anthropic API or any LLM.** The bridge is pure Python. Kubera's agents are LLMs; the bridge is plumbing.
- **Do NOT add a new database to Kubera.** If you need to store a Flint-side identifier per strategy, add a column to Kubera's `strategies` table via a migration function, don't spin up new state.

## The four functions to implement

All live in `orchestrator/flint_bridge.py`. Each must be independently testable (no shared state between them beyond the filesystem and the Flint venue).

### 1. `generate_strategy_code(strategy_artifact: dict, output_dir: Path) -> Path`

**Input**: a Kubera strategy artifact dict conforming to `schemas/strategy.schema.json` in the Kubera repo. Key fields: `strategy_id`, `parent_signal_id`, `signal_construction.formula`, `signal_construction.lookback_window`, `signal_construction.rebalance_frequency`, `universe.specification`, `risk_profile.max_position_pct_nav`.

**Output**: path to a Python file containing a Flint strategy class. File should be importable and runnable by Flint with no further modification.

**Approach**: Use a Jinja2 template (or f-string template if Jinja is overkill for this). Read one of Flint's existing example strategies first and use it as the skeleton. The signal formula in the artifact is pseudocode — you need to convert it to Python that Flint can execute. For POC, support a small set of formula patterns (z-score threshold, momentum rank, simple indicator comparison). If the formula doesn't match a known pattern, raise `UnsupportedSignalError` with the formula string in the message.

### 2. `run_backtest(strategy_path: Path, config: dict) -> dict`

**Input**: path to a Python file produced by `generate_strategy_code`, plus a config dict with at minimum `start_date`, `end_date`, `initial_capital`, `universe`.

**Output**: dict with these exact keys so it can be merged into the Kubera strategy artifact:
```python
{
    "oos_sharpe": float,
    "walk_forward_sharpe": float,  # may be None if walk-forward not run
    "max_drawdown_pct": float,  # negative number
    "turnover_annualized": float,
    "total_return_pct": float,
    "trades_count": int,
    "correlation_to_live_book": float | None,  # None if no live book to compare against
    "oos_period": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"},
    "transaction_costs_bps": float,
    "slippage_model": str,
    "raw_flint_output_path": str,  # path to Flint's own output for debugging
}
```

**Approach**: Invoke Flint's backtest entry point. This is whatever Flint actually exposes — check the repo for a `flint.backtest.run()`, a CLI like `python -m flint backtest`, or a class like `BacktestEngine(strategy).run()`. Read the actual Flint code before writing the call. Parse Flint's results object and normalize to the dict above.

If Flint's backtest takes 20+ minutes for a realistic dataset, consider running it in a subprocess with a timeout. The Kubera scheduler will be blocked during the call; that's OK for POC but document it.

### 3. `start_paper(strategy_path: Path, config: dict) -> str`

**Input**: strategy file path, config with `initial_capital`, `max_position_size`, `venues` (list of venue names Flint supports), `kill_switch_pct` (auto-halt if down this much).

**Output**: a Flint-side identifier (string) that can be used later to poll fills and to stop the strategy.

**Approach**: Invoke Flint's paper-mode deployment. If Flint has a paper daemon that runs continuously, this function starts a new paper strategy and returns its ID. If Flint's paper mode is invoked per-bar or per-tick, start the necessary background process and return a handle.

Critical: write the Flint ID back to Kubera's ledger immediately. Add a `venue_paper_id` column to Kubera's `strategies` table if it doesn't exist:

```sql
ALTER TABLE strategies ADD COLUMN venue_paper_id TEXT;
ALTER TABLE strategies ADD COLUMN venue_live_id TEXT;
```

Provide a migration function `apply_flint_migrations(ledger_path: Path)` that runs idempotently.

### 4. `poll_paper_fills(venue_paper_id: str, since: datetime) -> list[dict]`

**Input**: Flint's paper-mode ID from `start_paper`, and a timestamp cutoff (only return fills after this).

**Output**: list of fills conforming to Kubera's `paper_fills` schema:
```python
[
    {
        "instrument": str,
        "side": "long" | "short",
        "size": float,
        "fill_price": float,
        "filled_at": str,  # ISO 8601
        "pnl_contribution_usd": float,
    },
    ...
]
```

**Approach**: Query Flint's paper engine for fills since the timestamp. If Flint stores fills in a database/file, read from there. If Flint exposes them via API, call that. Normalize.

Return `[]` if no fills since the timestamp — not an error.

## Integration with Kubera's scheduler

Once the four functions work standalone, modify Kubera's `orchestrator/scheduler.py`:

1. **Replace `mock_run_tech()` with a `real_run_tech()`** that:
   - Reads approved signals from the ledger
   - For each, loads the signal JSON, builds a strategy artifact with placeholder backtest fields
   - Calls `generate_strategy_code` → writes file to `firm/strategies/<strat_id>/strategy.py`
   - Calls `run_backtest` → merges real results into the artifact
   - Calls `start_paper` → stores `venue_paper_id` in the strategies table
   - Inserts the strategy row with stage='backtested' (auto-promoter will advance it)
   - Marks parent signal as `in_implementation`

2. **Replace `tick_paper_trading()`'s random-walk logic with `poll_paper_fills`**:
   - For each strategy with non-null `venue_paper_id` and stage in (`paper_trading`, `live_simulated`), call `poll_paper_fills` with the last-polled timestamp
   - Insert returned fills into `paper_fills` table
   - Update strategy's aggregate `paper_pnl_usd`, `paper_sharpe`, `paper_days_completed`

3. **Keep mock mode working.** Don't delete the mock functions — the `--mock` flag on the scheduler should still route to them so you can test the rest of the system without touching Flint. Both modes must coexist.

## What to build and test, in order

1. Read one or two existing Flint strategies to learn the shape
2. Build `generate_strategy_code` against a hardcoded toy artifact; verify the generated file imports without error
3. Build `run_backtest` against the file from step 2; verify it returns a results dict
4. Build `start_paper` and `poll_paper_fills` against the same strategy; verify fills come back
5. Wire into scheduler; run one real tick in non-mock mode; verify the Kubera ledger updates correctly
6. Run scheduler for 10 ticks in non-mock mode; verify a strategy makes it from approved → backtested → paper_trading

## Failure modes to prevent

- **Silent failures from Flint subprocesses.** Always check exit codes and raise; don't swallow stderr.
- **Orphaned paper strategies.** If Kubera crashes after `start_paper` but before writing `venue_paper_id`, you've got a Flint strategy running with no Kubera handle. On scheduler startup, reconcile: list Flint's running paper strategies, match to Kubera's `venue_paper_id` column, stop any that don't match.
- **Fill duplication.** Poll uses a `since` cutoff; make sure you store the actual last-filled timestamp after each poll, not the polling timestamp. Otherwise a fill that arrives between polls can be missed or double-counted.
- **Backtest period leaks.** If the signal artifact specifies OOS as 2023-2025 and the researcher clearly backtested up to 2025-04, DON'T run the bridge's backtest on the same period. The bridge's backtest should use the most recent N months the researcher's preliminary stats did NOT cover. Specifically: derive the bridge's backtest period as [researcher_period.end, today] or fail if that window is too short.

## Sanity checks before declaring done

- `python -c "from orchestrator.flint_bridge import generate_strategy_code, run_backtest, start_paper, poll_paper_fills"` succeeds
- The bridge's four functions have docstrings naming the input and output schemas
- A single `pytest` or manual test file in `kubera/tests/test_flint_bridge.py` that runs all four functions against a toy strategy end-to-end
- Real-mode scheduler tick produces a real backtested strategy in the Kubera ledger, with `oos_sharpe` that isn't a random number between 0.5 and 2.0
- `deploy_live()` stub exists and raises `NotImplementedError` with a clear message

## Things not to do

- Do not add features "while you're in there." The bridge is scope-creep-prone. Build the four functions, wire them in, stop.
- Do not convert Kubera's SQLite ledger to something else. SQLite is deliberate.
- Do not add new dependencies to Kubera without noting them in `requirements.txt` and explaining why in a one-line comment.
- Do not write speculative code for live trading beyond the stub.
