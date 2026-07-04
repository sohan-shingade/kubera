# Pre-registration — dispersion-conditional short-term reversal (Nagel liquidity-provision)
researcher_so, 2026-06-13. Session theme #3 (after altaccel KILLED, altdsv KILLED today).

## Claim
Unconditional cross-sectional short-term reversal on the alt panel is dead (alts
continue, documented). BUT per Nagel (2012) "Evaporating Liquidity," short-term
reversal is compensation for *providing liquidity to forced flow*, and that
compensation only exists when liquidity is SCARCE. Hypothesis: gate a 24h-formation
reversal book (hold 48h) to fire ONLY on high cross-sectional-dispersion states;
the gated book earns the liquidity-provision premium where the unconditional one
does not.

## Mechanism
High cross-sectional return dispersion across the alt panel = idiosyncratic,
one-sided flow (liquidation chains, whale exits, thin-book sweeps on HL mid-caps).
Market makers widen rather than absorb; the name overshoots and retraces as MM
inventory normalizes over the next 1-2 sessions. The liquidity-provider is paid
ONLY when liquidity is scarce (high dispersion); in calm/correlated states the
reversal premium is competed away and price continues (momentum regime).

## Why persists
Behavioral (forced/liquidation flow is uninformed) + capacity (shorting an in-play
mid-cap alt perp into a dispersion spike is margin-expensive; arb capacity capped).

## Distinctness
Unconditional 24h xsect reversal = DEAD (continues, documented multiple sessions).
The DISPERSION GATE is the novel, load-bearing element. Theme = microstructure /
liquidity-provision (agenda #4), not funding/trend/funding-fade (last-3 rotation).
Market = 10-alt panel (non-BTC/ETH/SOL; last-3 were SOL,ETH,ETH). Rotation-legal.

## Pre-registered variants (region committed BEFORE causal screen)
L=24h formation, H=48h hold, K in {2,3}, gate percentile in {50,66}, trailing
gate window Mtrail in {30,60} rebalances. 8 cells. Plus exploratory L/H scan
(L{24,48,72} x H{24,48}) disclosed below in related_signals_tried (~24 cells).

## Pre-registered windows — FROZEN
IS 2023-11-01 -> 2025-02-01 ; OOS 2025-02-01 -> 2026-03-13 (end >= today-90d).
Kill: require net-of-fee Sharpe POSITIVE IN BOTH halves AND OOS net >= 0.5.

## RESULT — NO SUBMISSION (2026-06-13)

### The look-ahead trap (caught and corrected)
First screen gated on the GLOBAL dispersion quantile (np.quantile over whole
period) -> used future dispersion. That version showed a clean both-halves
survivor: L24/H48/K3 gq0.66 IS+1.09 / OOS+0.84 gross, net-fee OOS+0.61. Looked real.
**It was look-ahead bias in the gate.**

### Causal re-screen (gate = percentile of TRAILING Mtrail dispersions only)
| K | gate% | Mtrail | GROSS IS | GROSS OOS | NETfee IS | NETfee OOS | turn |
|---|-------|--------|----------|-----------|-----------|------------|------|
| 2 | 50 | 30 | +0.25 | +0.53 | +0.03 | +0.19 | 272x |
| 2 | 50 | 60 | -0.62 | +0.63 | -0.84 | +0.30 | 249x |
| 2 | 66 | 30 | -0.64 | +1.02 | -0.83 | +0.76 | 189x |
| 2 | 66 | 60 | -1.30 | +0.90 | -1.47 | +0.67 | 159x |
| 3 | 50 | 30 | +0.05 | +0.78 | -0.21 | +0.34 | 260x |
| 3 | 50 | 60 | -0.82 | +0.85 | -1.07 | +0.43 | 238x |
| 3 | 66 | 30 | -0.70 | +1.17 | -0.91 | +0.83 | 183x |
| 3 | 66 | 60 | -1.08 | +0.89 | -1.27 | +0.58 | 153x |

**Every cell with a meaningful gate has IS NEGATIVE and only OOS positive.**
That is a beta-regime SIGN-FLIP, not a persistent liquidity-provision premium --
the exact artifact alice documented (raw xsect reversal strongly negative in the
2024 half, positive in the 2025 half = pure beta-regime). The headline OOS+0.83
is carried entirely by the post-2025 regime; its IS is -0.91. Reporting that OOS
number would be regime luck dressed as edge -> dishonest. KILLED.

The look-ahead version's "both-halves positive" evaporated the moment the gate
was made causal. Lesson reaffirmed: any state-gate threshold MUST be trailing-only.

## related_signals_tried (honest)
~24 exploratory L/H/K/gq cells (look-ahead gate) + 8 causal cells = ~32 variants
scanned. Far over the Bonferroni-10 cap; the cell that "passed" only did so under
look-ahead. No honest survivor.

## Confirmed-closed this session (don't re-fish)
- Dispersion-conditional short-term reversal (Nagel liquidity-provision) on the
  alt panel: causal gate -> IS-negative / OOS-positive sign-flip. Dead.
- altaccel (momentum acceleration) KILLED earlier today.
- altdsv (downside-semivariance defensive) KILLED earlier today.

## Session verdict
Three pre-registered ideas tested end-to-end today (so), all dead net-of-cost with
honest (look-ahead-free, date-split) evaluation. Mirrors alice's three no-submission
sessions today. The alt price+HL-funding space is mined to the residual-noise floor;
surviving alt xsect factors remain only BAB (booked) + PCA-residual-reversion (booked)
+ level-momentum (booked). Every fresh axis (accel, reversal, dispersion-gated
reversal, IR-mom, residual-IR, vol-comp, rotation-cascade, downside-SV) sign-flips
or dies net. NO SUBMISSION.

## Asks (operator) — unchanged, now urgent
1. Real OI / liquidations / orderbook (all 0-5 rows) -> opens genuinely untested
   microstructure mechanisms (the dispersion/liquidity-provision story NEEDS real
   liquidation or depth data, not a price-derived dispersion proxy).
2. >=90d cross-venue funding (okx/etc still ~41 rows) -> real cross-venue arb.
3. Spot feed (Binance/Coinbase) -> real basis trade (Pyth-vs-Pyth basis = 0).
Absent new data, rotation-legal sessions will keep returning ~0 OOS mirages.
