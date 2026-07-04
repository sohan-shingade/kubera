# Finding — alice 2026-06-13 — BTC regime-gated reversal: NO SUBMISSION

## Pre-registered hypothesis (see alice_2026-06-13_btcregrev_prereg.md)
Kaufman efficiency-ratio (168h) gate would lift the BTC overreaction-fade by removing
loser trades taken in trend regimes. 4 variants, IS 2023-11-01→2024-12-31,
OOS 2025-01-01→2025-10-26 (both pre-dup, pyth-only, reproducible).

## Result: hypothesis FALSIFIED — the gate is inert
BTC 168h efficiency ratio is structurally tiny: median 0.076, p90 0.184, p99 0.299.
- ER<0.40 holds **100.0%** of bars → er_thr=0.40 ≡ no gate.
- ER<0.30 holds **99.1%** of bars → er_thr=0.30 removes ~1 trade.
The Kaufman ER never separates BTC into trend vs range at any threshold ≥0.30 (because
weekly BTC net-move ≪ summed hourly path — it's choppy at the 168h scale). Gating would
require er_thr ~0.15 (below the median), which was NOT pre-registered → chasing it = p-hack.

## What's left is a dup
Stripping the inert gate, the strategy reduces to plain overreaction-fade (z24h>thr, hold 24h):
numpy constant-notional, 5bp/side, no funding, no rf-adj:
| variant | IS net | OOS net | OOS trades | deploy |
|---|---|---|---|---|
| z2.0 h24 | 0.73 | 1.52 | 207 | 69% |
| z2.5 h24 | 0.11 | 1.07 | 174 | 58% |

This is the **sig_btcoverfade family** (btcoverfade2 z2.5 OOS~0.74-0.96; btcoverfade3 submitted).
z2.0 is just a looser threshold = re-fishing a closed cell (multiple-testing across sessions).
The OOS 1.5 is un-bridged numpy → mirage-suspect (rf=5% adj + real fills not applied;
prior numpy→bridge gaps: ETH vol-regime +0.72→−0.25, TIA fundfade).

## Decision: NO SUBMISSION
Both exit conditions from researcher_flint.md "When NOT to submit" hit:
(1) pre-registered novelty falsified; (2) residual edge dups an already-submitted family.
Submitting the ungated fade would be post-hoc (not pre-registered) AND a dup. Honest no-sub.

## Escalation (what would unblock real work)
The firm is mined across price/funding/trend/reversal/xsect on cached data. Net-new edges
need net-new DATA. Concrete asks (all flagged before in prior sessions, repeating):
- **Liquidations / open-interest feed** (tables exist, 0-5 rows). Real liq-cascade + OI-shift
  strategies are the agenda's #3/#5 and are completely untested for lack of data.
- **Spot feed** (Binance/Coinbase) for genuine basis trades (#2) — Pyth-vs-Pyth basis = 0.
- **Longer cross-venue funding** — OKX churned to ~3 days; useless for the #1 arb theme.
- **Volume on a single clean venue without the 4x dup** — volume now exists on hl/okx/gate
  but only post-2025-10-27 AND `_read_candles` 4x-dups every bar → microstructure (#4) is
  un-backtestable until the bridge filters venue or volume is backfilled onto the pyth rows.
