# Pre-registration — BTC CLV reversion — alice 2026-06-13

## Claim
On BTC daily bars, a close pinned near the LOW of the day's high-low range
(low Close-Location-Value) predicts a next-day bounce; a close pinned near the
HIGH predicts a mild fade. Trade the reversion of intrabar range position.

## Mechanism
CLV = (close - low) / (high - low), in [0,1]. A close near 0 means impatient/
forced sellers walked price down to the session low into the close; passive spot
DCA bids and Hyperliquid HLP market-makers absorb that flow and refill the book,
so the overshoot reverts. A close near 1 is the mirror (late chasers), faded more
weakly because crypto has an upward drift. This is the Nagel (2012) liquidity-
provision premium: the reverting leg is compensation for supplying liquidity to
impatient takers at intraday extremes. Participants: retail market-takers (flow),
HLP + spot DCA desks (liquidity providers). Friction: inventory risk borne by LPs.

## Why persists (behavioral + capacity)
Behavioral: retail end-of-day capitulation/FOMO is sticky and re-supplied daily.
Capacity: the edge is small per-trade and inventory-risk bounded, so large
basis desks can't scale into it enough to arb it away on a single name.

## Pre-registered OOS
Full window 2023-11-01 -> data end (~2026-05). Bridge splits IS/OOS halves;
report contiguous OOS half + walk-forward. No sliding after seeing IS.

## Pre-registered variants (CAP = 8, will not exceed)
CLV entry threshold lo in {0.15, 0.20, 0.25}  x  hold in {1d, 2d}  = 6 base.
Plus 2 reserved: symmetric (also short high-CLV) vs long-only.
Pick by IS, report honest related_signals_tried count.

## Kill criteria (don't submit)
- bridge trades_count < 50 over OOS
- net OOS sharpe < 0.3
- IS great / OOS zero (fit)
- sign-flip IS vs OOS half
