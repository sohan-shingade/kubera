# 07 — Governance, Human-in-the-Loop, Kill Switches

## What's automated vs. what requires human signoff

| Decision | Who decides | Reversible? |
|---|---|---|
| "Is this hypothesis worth reviewing?" | orchestrator validator | yes (researcher resubmits) |
| "Is this hypothesis defensible?" | `qsd_<platform>` | yes (researcher revises) |
| "Does this code correctly implement the hypothesis?" | `qt_<platform>` (or qsd if merged) | yes |
| "Does this backtest meet paper promotion thresholds?" | `auto-promoter` + `risk_<platform>` | yes (demote) |
| "Does this paper strategy meet live_simulated thresholds?" | same | yes |
| "Does this live_simulated strategy advance to pending signoff?" | same | yes |
| **"Does this strategy get real capital?"** | **CIO (human)** | **yes (ops_flint can demote)** |
| "Should this strategy be killed?" | `ops_<platform>` OR CIO | depends on condition |
| "Should the whole firm halt?" | CIO (normally), ops agent in emergency | yes (rm HALT file) |
| "Should a new firm be added?" | CIO | yes (firm can be deactivated) |
| "Should a researcher's quota change?" | CIO OR attributor recommendation | yes |

**The one non-automated decision:** `live_pending_signoff → live_real`. Everything else runs autonomously.

## The CIO role

The **Chief Investment Officer** is the human operator. Responsibilities:

1. **Live-real signoff.** Review each strategy that reaches `live_pending_signoff` on the dashboard. Approve via `kub strategy approve-live <strat_id> --cio <name>` or dashboard button.

2. **Firm-level capital allocation.** Set `max_gross_exposure_firm` per firm. Redistribute based on track record. Adjust as markets change.

3. **Halt decisions.** `touch firm/HALT` (firmwide) or `touch firm/HALT_<platform>` (one firm) in response to market events, regulatory changes, or operational issues.

4. **Policy review.** Weekly review of `firm/<platform>/risk_policy.yaml`, `promotion_rules`, `research_agenda.md`. Adjustments are code-reviewed changes, committed to git.

5. **Agent hiring and firing.** Register new agents (add diversity) or deactivate underperforming ones based on attributor reports.

6. **Incident response.** When the watchdog auto-HALTs, CIO investigates and decides resume vs kill.

The CIO is NOT expected to review every strategy's backtest, every rejection, or every signal. The stage machine does that. The CIO's time scales ~15 min/day once the system is in steady state, most of which is looking at the dashboard.

## Kill switches

Multiple levels, each reversible unless noted:

### 1. Strategy-level pause

Any agent (ops, risk, attributor) can mark a strategy `paused`:
```sql
UPDATE strategies SET stage='paused' WHERE strategy_id=?
```
- Stops promotion + polling
- Paper session stays alive (data still collected)
- Reversible: update stage back to previous

### 2. Strategy-level kill

For `live_real` strategies that must stop NOW:
```sql
UPDATE strategies SET stage='killed' WHERE strategy_id=?
```
- Sends the Flint kill endpoint: `POST /api/v1/paper/kill` with `close_positions=true`
- For live_real: routes the kill through `live_executor_<platform>` which closes via broker API
- Reversible *stage-wise* but positions are already closed; promotion path starts from `backtested` again

### 3. Firm-level halt

```bash
touch firm/HALT_flint
```
- Scheduler skips all Flint-firm ticks
- Live strategies continue running (they're on flint serve, not the scheduler) — but no NEW research, promotion, or reconciliation happens
- If you want live strategies to stop too, combine with individual `kill`s
- Reversible: `rm firm/HALT_flint`

### 4. Global halt

```bash
touch firm/HALT
```
- ALL firms pause
- Same semantics as firm halt but across all firms
- Reversible

### 5. Watchdog auto-halt

The scheduler has a watchdog process that auto-halts when:
- Token budget per day exceeded (currently 10M ceiling, configurable)
- Python traceback in scheduler log (rare; indicates crash)
- A strategy reaches `live_pending_signoff` (surfaces for CIO review — not really a "halt", just pauses autonomous promotion until CIO acts)
- Disk space low
- Scheduler unresponsive for > 30 min

Watchdog writes `firm/HALT` and notes the reason in `firm/phase<N>_status.txt`.

### 6. Broker-level kill (future, for live_real)

Independent of Kubera, CIO can always go direct to the broker (Hyperliquid web, IB client) and close positions. This is the ultimate fallback — if Kubera is broken, the operator has the keys. For this reason, Kubera must NEVER lock the operator out of direct broker access (no API-only keys that the operator can't also use).

## Audit trail requirements

Everything important goes in the ledger. **No decision is valid if it's not in the ledger.**

Required rows for any live-real action:
- `transitions` row with actor, timestamp, reasoning
- `strategies.human_signed_off_by` + `human_signed_off_at` populated
- If demotion/kill: reason written to ledger annotation
- If broker-side override: `ops_journal.md` entry describing what the operator did manually

This is standard prop-trading audit discipline and matters when something goes wrong.

## The `/live_real` bar

What should actually make the CIO click approve?

A minimum checklist the dashboard should display per strategy in `live_pending_signoff`:

- [ ] Strategy has ≥30 days in paper_trading
- [ ] Strategy has ≥30 days in live_simulated
- [ ] Paper Sharpe ≥ 1.0
- [ ] Live-simulated Sharpe ≥ 1.0
- [ ] |live_sim_sharpe - paper_sharpe| ≤ 0.3 (reconciliation)
- [ ] Max drawdown in paper + live_sim combined < firm's policy cap
- [ ] Strategy's `correlation_to_live_book` ≤ 0.7 against current live book
- [ ] Firm's `max_gross_exposure_firm` has headroom for this strategy's planned size
- [ ] `risk_<platform>.approved = true` for current day
- [ ] Strategy's source researcher has attribution score > 0 (isn't consistently losing money)
- [ ] `strategy.py` has been reviewed (code_quality_score ≥ 3 / 5 from qt)

If any box is unchecked, the dashboard disables the approve button. If all boxes are checked, the CIO still makes a judgment call — the checklist is necessary, not sufficient.

## Compliance

Not built. When first firm goes live_real:

- **Determine** if the operator's jurisdiction requires registration for algorithmic crypto trading (usually no for personal accounts; yes for managed money)
- **Record-keeping**: the ledger already provides this, but ensure backup offsite
- **Best execution**: the reconciler helps here — document slippage and market-impact tracking
- **No front-running**: not a Kubera concern but the operator should ensure external information (research agenda updates, etc.) doesn't get into trade decisions in ways that create conflicts

## When to escalate from operator to professional

Mark these as *not negotiable* signals the operator should pause live trading and consult:

- First unexplained >10% drawdown in a day
- Any regulatory inquiry (email from a venue's compliance team, SEC subpoena, etc.)
- Any loss > $50k that can't be attributed to a specific strategy's known risk profile
- Discovery of a bug that affected live decisions (even if no loss — audit implications)
- Any strategy that systematically exceeds its sizing limits (this is a codebase bug, not a strategy bug; it means the enforcement layer is broken)
