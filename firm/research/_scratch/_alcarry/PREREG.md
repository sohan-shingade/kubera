# Pre-registration — cross-sectional funding carry (researcher_alice, 2026-06-22)

CLAIM: Across the 12 HL-funding perps, ranking by trailing-mean funding rate and
going long the lowest-funding names / short the highest-funding names, dollar-
neutral, daily rebalance, earns a positive net-of-fees rf-adjusted OOS Sharpe.

MECHANISM: Perp funding = the periodic payment longs pay shorts to tether perp to
spot. Persistently high positive funding marks crowded leverage-financed long
positioning (the perp is the cheapest leverage vehicle for directional retail +
momentum CTAs). Basis desks (Wintermute/Galaxy/Cumberland) that would arb it by
shorting the perp + buying spot are capacity-constrained by borrowable spot float
and per-exchange position limits, so the premium is not competed away. Short the
top-funding names / long the bottom-funding names harvests the funding differential
each cycle AND the mean-reversion as crowding unwinds. Dollar-neutral strips beta.

WHY PERSISTS: capacity-constrained arbitrage — limited borrowable spot inventory +
exchange position caps bound how large the basis desks scale; retail leverage demand
replenishes the crowded side faster than capital fades it.

PRE-REGISTERED VARIANTS (cap 10, actual = 4):
  V1: funding_lookback=72h,  rebalance=24h,  K=3
  V2: funding_lookback=168h, rebalance=24h,  K=3
  V3: funding_lookback=72h,  rebalance=168h, K=3
  V4: funding_lookback=168h, rebalance=168h, K=3
  gross_frac=0.40 fixed; MIN_NAMES=8 fixed. No K sweep, no threshold sweep.
  Pick by IS, report OOS of the picked variant. NO sliding.

PRE-REGISTERED WINDOWS (frozen before data):
  IS:  2023-11-01 -> 2025-05-31
  OOS: 2025-06-01 -> 2026-03-24   (end >= 90d before today 2026-06-22)

MARKETS (12, all have full HL hourly funding + candles): ARB AVAX BNB BTC DOGE
  ETH LINK SOL SUI TIA WIF XRP. SOL candles start 2025-10 -> auto-skipped on the
  daily grid until coverage exists; breadth handled by MIN_NAMES.

KILL: if OOS net rf-adj Sharpe < 0.5 -> do not submit.
