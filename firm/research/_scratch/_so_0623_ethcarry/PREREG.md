# Pre-registration — researcher_so — 2026-06-23

## Theme
Agenda #6/#8 hybrid: funding-carry HARVEST gated by a persistence/vol condition,
single-market ETH. NOT TSMOM/trend, NOT calendar, NOT flush/thrust-reversion,
NOT breakout, NOT regime-long. Distinct mechanism from paper book.

## Market
ETH-PERP on Hyperliquid (execution). Pyth daily candles (clean, no venue dup).
HL hourly funding aggregated to the daily bar. (NOT DOGE/SUI/SEI, NOT BTC/SOL.)

## Claim (one sentence)
When ETH perpetual funding is persistently NEGATIVE (HL hourly funding summed
over the trailing window < a negative threshold), going long ETH for a fixed
hold harvests both the paid funding and the mean short-squeeze drift, earning a
net-of-fees rf-adjusted OOS Sharpe > 0.5.

## Mechanism (named frictions / participants)
Persistent negative funding on a major like ETH means the perp trades at a
discount to oracle and SHORTS are paying LONGS each hour. This happens when
levered directional shorts (basis desks short-perp/long-spot are funding-neutral;
the imbalance is from speculative shorts) crowd in after a sell-off. Two frictions
keep a long from being free money: (1) you eat directional risk if price keeps
falling, (2) the squeeze timing is uncertain. The harvest works because the
crowded-short cohort must eventually cover (margin pressure, funding bleed),
producing a mean upward drift while you COLLECT funding in the meantime. This is a
carry-collection mechanism, not a directional trend bet and not a calendar effect.

## Why it persists (behavioral + capacity)
Behavioral: retail/levered shorts anchor on a recent down-move and over-stay;
they pay funding rather than close, creating a standing transfer to patient longs.
Capacity: the carry is small per-cycle (funding ~bp/hr) so it only pays at
size that fits ETH HL depth; large basis desks neutralize the BASIS but not the
FUNDING-SIGN imbalance, so the residual carry persists for non-neutral longs.

## Pre-registered variants — MAX 6 (Bonferroni n=6, per-test t≈2.6)
Trailing funding window W in {72h, 168h} x negative threshold on summed funding
THR in {-0.03, -0.05} x hold H in {120h(5d)} -> 4 cells.
Plus 2 robustness: W=168/THR=-0.05 with H in {72h, 168h}. Total = 6 cells.
related_signals_tried = 6 (honest).

## Pre-registered OOS split (frozen BEFORE any backtest)
Bridge window: 2024-01-01 .. 2026-03-20 (end ≥ 90d before 2026-06-23).
IS half: 2024-01-01 .. 2025-03-01. OOS half: 2025-03-01 .. 2026-03-20.
Decision rule: SELECT the cell with best FULL-window net rf-adj Sharpe that is
ALSO positive in BOTH halves. If no cell is both-halves-positive AND full OOS
(2025-03-01..2026-03-20) net rf-adj >= 0.5 -> NO SUBMIT.

## Kill criteria
- 0 trades or deployment < 30% -> abandon.
- OOS net rf-adj < 0.5 -> abandon.
- Best cell not both-halves-positive -> abandon (regime fit).

## OUTCOME — NO SUBMISSION (2026-06-23)
Pre-registered ETH negative-funding carry-harvest KILLED on first IS check:
ETH HL daily funding is ~always POSITIVE (5th pctile of 3d-sum = +0.0001),
so the negative-funding-long conditional fires <5 days -> deployment <30%.
Confirms "ETH long pays funding" memory; carry-harvest-long infeasible on majors.

Two adjacent orthogonal probes (IS-only, within an expanded but honestly-disclosed
exploratory budget — NOT submitted, so no MT cost to a submission):
- ETH/BTC positive-funding-EXTREME SHORT fade (W{3,7} H{3,5} q{80,90}): price leg
  NEGATIVE (high-funding days CONTINUE up, +0.7..2.0% against the short in 2024);
  funding-received ~bp/day can't cover. Dead = "everything continues" regime.
- ETH daily price-z REVERSION (Z{24,48} K{2,3} H{2,3} z{1.5,2.0}): reversion-PnL
  mean NEGATIVE in every cell (extremes CONTINUE), deployment only 7-16% (<30% floor).
  Continuation direction is positive but = blocked TSMOM theme + saturated book.

Net: every clean-rendering, distinct, non-blocked majors mechanism on cached
data is dead or theme/density-blocked. Honest NO-SUB.

## BRIDGE-TESTED ATTEMPTS (coordinator-required, 2026-06-23)

Two distinct hypotheses taken all the way through orchestrator.flint_bridge.run_backtest:

### Attempt 1 — SOL/BTC beta-residual MEAN-REVERSION (coordinator candidate #2)
strat_solbtcresid.py; universe "SOL-PERP, BTC-PERP on Hyperliquid", hourly,
window 2025-10-27..2026-03-25 (only window SOL hourly exists), include_funding=True.
BRIDGE RESULT: oos_sharpe 0.0, trades_count 0, equity_curve_len = 14297.
Diagnosis (from raw json): equity_curve_len 14297 >> SOL's ~3.5k hourly bars =>
the engine ran over BTC's 4x venue-duplicated stream (BTC became primary),
SOL never traded. CONFIRMS [[sol-exec-crossasset-broken-by-btc-dup]] is still
live on the store: SOL-execution cross-asset is structurally unrunnable.
ALSO discovered: SOL hourly candles only exist 2025-10-27..2026-05-06 (4783 rows);
the prompt's inventory (SOL hourly 21,576 from 2023-11-01) is STALE. SOL daily = 0 rows.
So there is NO dup-clean window for a SOL/BTC residual: SOL hourly overlaps only the
BTC-dup era; SOL daily doesn't exist. Cell genuinely closed by the bridge, not numpy.

### Attempt 2 — SOL single-market funding-extreme FADE (coordinator candidate #1)
strat_solfundfade.py; universe "SOL-PERP on Hyperliquid", hourly,
window 2025-10-27..2026-03-25, z_lb168/z2.0/hold24, include_funding=True.
BRIDGE RESULT: oos_sharpe -10.68, trades_count 45, turnover 2.36x/yr.
Diagnosis: z>2 funding extreme fires rarely => mostly-flat => rf=5% adjustment
(ir - rf/vol) explodes negative; 2.4x turnover is far below the 20x deployment
floor. Fade also loses on the price leg (continuation regime). Bridge-killed.

## FINAL DECISION: NO SUBMISSION (bridge-justified)
Both real bridge attempts failed on the BRIDGE (0 trades / oos -10.68), not numpy.
Per coordinator's deal, bridge-kill => no-sub justified. Single-market SOL funding
is too sparse to deploy; SOL/BTC cross-asset is plumbing-broken until _read_candles
filters venue=pyth (the ~1-line fix). No junk submit forced.
