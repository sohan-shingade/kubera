# Pre-registration — Alt flush-reversion (long-after-dump), fresh market

Theme: mean-reversion / overreaction-fade (LONG oversold bounce). NOT in last-3
submissions (dogetsmom=trend, suilvbrk=breakout, xrptueshort=calendar).
[Discarded en route: a SHORT pump-fade-with-funding thesis — killed empirically
on the bridge: alts trend not revert on up-moves, and alt funding is absent in
the store, so the carry kicker doesn't exist. Pivoted to the documented survivor
reversion: long-after-dump.]

CLAIM: On liquid alt perps, a >10% drop over 48h (a flush) overshoots and partly
mean-reverts; buying the flush and holding ~72h earns a net-of-fees rf-adj Sharpe
>= 0.5 on a held-out window.

MECHANISM: forced de-leveraging — cascading long liquidations + margin calls on a
thin alt order book push price below fair value faster than patient value buyers
and basis desks can step in (their capital is risk-budget-constrained and slow to
redeploy mid-cascade). Once the forced-seller cohort is exhausted, price snaps
back toward the pre-flush level over the next 1-3 days.

WHY PERSISTS: capacity / limits-to-arbitrage — the liquidity that would absorb a
flush instantly is structurally thin on alt perps (small books, risk-limited
market makers who widen during cascades), so the overshoot clears gradually, not
instantly. Behavioral disposition (panic selling at the lows) reinforces it.

PRE-REGISTERED VARIANTS (cap 10, frozen before OOS):
  markets: {ARB, AVAX, SEI, INJ}  (4)
  flush threshold thr (48h ret): {-0.10, -0.15}  (2)
  LB=48h, HOLD=72h fixed.  => 4 x 2 = 8 variants. LONG-only.
  Select single best by IS, report its OOS once. tried = 8.

WINDOWS (frozen):
  IS:  2023-11-01 -> 2024-12-31   (tune/select here only)
  OOS: 2025-01-01 -> 2026-03-25   (report; end >= 90d before today 2026-06-23)

SELECTED: SEI-PERP, LB48, thr-0.10, H72 (IS rf-adj Sharpe 1.359, 52 trades).
OOS rf-adj Sharpe 0.768, gross 0.850, 44 trades, turnover 65x, ret +50%, dd -35%.
Bit-identical across 3 fresh procs.
