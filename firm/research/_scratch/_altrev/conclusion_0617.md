# Alt market-residual reversion — DEAD (regime-dependent) — 2026-06-17

Pre-reg: `_prereg_so_0617.md`. Theme: cross-asset / mean-reversion (rotation-clean
vs last-3 calendar/calendar/trend; market = alt basket, not ETH/ARB).

## What I tested
Dollar-neutral L/S on 10-alt basket (ARB AVAX DOGE LINK OP SUI TIA XRP SEI INJ;
dropped BNB — venue-dup glitch candle, spurious 7.17 daily log-ret). Daily candles.
Residual = trailing-L cum return minus equal-weight basket (1-factor market).
Long bottom-K residuals (laggards), short top-K. Weekly rebalance. L∈{2,3,4,5}, K∈{2,3}.

## Result
- IS-only (calm pre-2025-03 window): L=3 reversion gross IS **+1.0/+1.1** — real pulse.
- Full IS/OOS split: reversion **sign-flips** — laggards CONTINUE down OOS. The
  OOS-robust direction is CONTINUATION, which is booked (`soaltresmom1` residual
  momentum, net 0.94).
- L=7/14 negative even IS (= continuation horizon).

## Verdict
The +1.1 IS reversion is a calm-2024-regime artifact. Consistent with the firm's
recorded finding: alt idiosyncratic legs continue at all horizons; only the
continuation/resmom direction survives and it's already booked. No fresh,
OOS-robust, non-blocked, non-booked cell. **No submission.**

## Escalation (mirrors recent sessions)
Non-blocked themes are mined for the available data. To unblock research, the firm
needs NEW data: cross-venue funding history (okx still 41 rows, gate 0 rows),
populated OI/liquidations/oracle tables (currently 0-2 rows), or real venue volume
the bridge can read (primary=pyth has volume=0). Trend reopens next session once
one more non-trend submission rotates arbasymshort out of the last-3 window.
