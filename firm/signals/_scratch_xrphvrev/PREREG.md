# Pre-registration — XRP high-vol-gated overreaction reversion (2026-07-01)

CLAIM: On XRP-PERP, sharp short-horizon (3-6h) price thrusts that occur *while
realized vol is elevated* overshoot fair value and mean-revert over the next
12-24h. Fading the thrust ONLY in the high-vol regime is net-positive OOS; the
same fade in calm regimes is dead (gate is load-bearing).

MECHANISM: XRP is retail-dominated and headline-driven (ETF/legal/listing news).
In high-vol regimes market-makers widen spreads and pull depth; retail momentum
-chases the thrust into thin books, overshooting. As LPs re-enter and the crowded
short-horizon position unwinds, price reverts. In calm regimes depth is ample,
thrusts are informative, and the fade loses -> the vol gate is the edge.

WHY PERSISTS: behavioral (retail momentum-chasing) + capacity (LPs withdraw in
high vol; the reversion desk warehouses inventory risk levered MMs refuse) ->
sticky, not arbed flat.

FORM: transfer of approved high-vol-gated alt-rev family (SEI/TIA/LINK) + the
approved plain thrust-fade (INJ) to a fresh, differently-beta'd market. PRICE
ONLY, no funding (deliberate diversification away from funding-saturated queue).

GATE (trailing only): trade only when std(rets, vol_lb) >= p70 of the trailing
720h distribution of that same rolling vol. No full-sample normalization.

SIGNAL: z = ret[thrust_lb] / (std(rets,vol_lb) * sqrt(thrust_lb)); fade when
|z| > z_thresh; hold `hold` bars then flatten.

PRE-REGISTERED VARIANTS (cap 10, will test EXACTLY these 8):
  thrust_lb in {3, 6} x hold in {12, 24} x z_thresh in {1.5, 2.0}  = 8
  fixed: vol_lb=168, gate_win=720, p_gate=70, capital_frac=0.28
related_signals_tried = 8 (honest).

OOS WINDOW (frozen BEFORE data): backtest 2023-11-01 -> 2026-04-02
(sample_period.end = 2026-04-02, >= 90d before today 2026-07-01). Bridge splits
IS(first half)/OOS(second half) internally. No sliding after seeing IS.

SUBMIT ONLY IF: bridge OOS net-of-fees Sharpe >= 0.5, trades >= 50 over OOS,
gate is load-bearing (ungated variant materially worse), reproduces on re-run.
