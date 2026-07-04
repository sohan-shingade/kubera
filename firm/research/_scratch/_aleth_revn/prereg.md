# Pre-registration — alice 2026-06-22 — ETH daily mean-reversion (overextension fade)

## Claim (one sentence)
On ETH-PERP, when the daily close deviates sharply (trailing z-score) below its
short-window mean, the next 1-3 days partially revert — a buy-the-dip/fade-the-flush
mean reversion that earns net-of-fee positive Sharpe.

## Mechanism (named frictions / participants)
ETH perp flushes are amplified by leveraged-long liquidations on HL/Binance: a fast
down-move trips maintenance margins, forced market-sells cascade through thin perp
depth, and the mark overshoots fair value. The forced-seller cohort (liquidation
engines) is price-insensitive and completes within hours; once they are done, passive
basis desks and spot-accumulators (who treat a discounted perp as cheap inventory)
step back in, pulling the mark back toward the index. The friction is the temporary
imbalance between price-insensitive forced flow and slower discretionary liquidity.

## Why it persists (behavioral / capacity / informational)
Behavioral + capacity: the reversion is left on the table because catching a falling
knife is psychologically and risk-management-hard for discretionary desks (drawdown
during the flush), and the basis-desk capacity that would arb it fully is finite and
deployed across many names. The edge is a risk-premium for providing liquidity into
forced flow, not a free lunch — so it survives but stays modest.

## Direction
LONG-only fade of negative overextension (long-the-dip). Short side of price
overextension is contaminated by trend-continuation on alts/ETH per prior work, so
asymmetric long-only.

## Pre-registered variants (MAX, will not exceed)
Total = 6:
  z-window in {20, 30} days  x  entry-z threshold in {-1.0, -1.5, -2.0}
Hold = fixed exit when z recovers above 0 (or max-hold). Hold/exit fixed, NOT swept.
I will pick the single best by IS Sharpe and report tried=6 honestly.

## Pre-registered OOS window (frozen now)
IS:  2023-11-01 -> 2025-04-01
OOS: 2025-04-01 -> 2026-01-15  (end >= 90d before today 2026-06-22)
Daily bars. rf=5%. 5bp taker fee (bridge default).

## Kill criteria
- bridge OOS net Sharpe < 0.5  -> abandon
- trades_count OOS < 50        -> abandon
- IS and OOS sign-flip         -> abandon (regime bet)
