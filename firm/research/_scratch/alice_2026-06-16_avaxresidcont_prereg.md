# Pre-registration — alice 2026-06-16 — AVAX beta-residual continuation

## Rotation check
- Last 3 submissions: sig_arbasymshort (ARB / short-trend), sig_solfundslp01 (SOL / funding term-structure), sig_xrpcapbounce (XRP / capitulation-semivar).
- Markets to AVOID (last 3): ARB, SOL, XRP. -> picking **AVAX-PERP** (clean).
- Themes to AVOID (last 3): trend, funding, capitulation/semivar. -> picking **cross-asset correlation (agenda #7)** (clean).

## Claim (one sentence)
A liquid alt's BTC-beta residual return exhibits short-horizon idiosyncratic
CONTINUATION: when AVAX's trailing residual (return net of its rolling BTC beta)
is positive, the next-horizon AVAX return is positive on average, and vice-versa.

## Mechanism (named frictions / participants)
Alt idiosyncratic dislocations (listing flows, ecosystem news, single-name
liquidation pockets on Hyperliquid) move the alt away from its BTC-driven fair
value. Market-makers (Wintermute, GSR) who warehouse the alt inventory hedge the
BETA leg cheaply in deep BTC perps but cannot instantly offload the IDIOSYNCRATIC
leg — capacity in single-alt books is thin. They widen and lean, so the residual
push persists for hours-to-days before fundamental/arb flow closes it. Net: the
residual trend continues over short horizons rather than mean-reverting.

## Why it persists (capacity)
Capacity-limited: the idiosyncratic alt risk cannot be cheaply hedged or
warehoused at size; only BTC beta is liquid. Desks therefore price-in the
residual gradually. Edge is small per name and capped by single-alt depth
(< ~$5M), which is why it is not arbed flat.

## Pre-registered variants (CAP = 6, will NOT exceed)
- residual lookback K in {48, 72, 168} hours (3)
- leg: long_only vs long_short (x2)
= 6 variants. beta-window FIXED at 168h. min-hold FIXED 12h (turnover control).
Bonferroni n=6 -> need t ~ 2.6.

## Pre-registered OOS window (frozen)
- Full bridge window: 2023-11-01 .. 2026-03-15 (end >= 90d before today 2026-06-16).
- Bridge internal IS/OOS split as-is; report bridge oos_sharpe + walk_forward.
- Reproducibility: run strategy.py through bridge 3x, require spread < 0.1 Sharpe.

## Kill conditions (don't submit if)
- bridge trades_count < 50 over OOS, or deployment < 30%
- net-of-fees oos_sharpe < 0.5
- IS and OOS halves disagree in sign
- 3-run reproducibility spread > 0.1
