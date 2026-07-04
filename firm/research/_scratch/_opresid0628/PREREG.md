# Pre-registration — alice 2026-06-28 — OP residual-continuation transfer

## Rotation check
Last-3 submissions: tiacarry (carry/term-structure), altwkcal (calendar), memecplx
(basket momentum). Theme here = cross-asset idiosyncratic residual (agenda #7) — NOT
in last 3. Market OP-PERP: not in last 3 (TIA/alt-basket/meme). Paper book has no OP
strategy and no OP residual.

## Claim
OP-PERP's idiosyncratic residual return (after hedging its rolling 168h beta to an
equal-weight clean-pyth alt basket {ARB,BNB,DOGE,LINK,XRP}) CONTINUES for ~a day:
single-name Superchain/Base/OP-Stack rotation flow arrives as child orders HL MMs
cannot distinguish from beta inside the execution window, so the idio move extends.

## Why this is a transfer, not a fish
Engine is the VERBATIM approved sig_avaxresid621 construction (W168/F18/H24/z1.5/gf0.40).
I am applying it to ONE pre-registered fresh name chosen EX-ANTE, not grid-searching
params. OP chosen because: (a) liquid L2 with idiosyncratic Superchain narrative flow;
(b) full hourly history (22,858 rows); (c) NOT booked; (d) OP has NO HL funding, so it
escapes the funding-drag dd-catch-22 that killed the WIF residual transfer (06-23).

## Pre-registered variants (HARD CAP = 1 cell; related_signals_tried disclosed = 7)
ONE cell: W168/F18/H24/z1.5/gf0.40. No grid. (Disclosure: the residual-continuation
ENGINE family has been tried on avax[booked]/tia[booked]/jup/inj/sei/sui/pyth/wif across
prior sessions; counting the family, honest related_signals_tried for the engine ~= 7+.)

## Pre-registered OOS window (FROZEN)
Full: 2023-11-01 -> 2026-03-20. Split at 2025-03-01 (same as avax).
IS  = 2023-11-01 -> 2025-03-01
OOS = 2025-03-01 -> 2026-03-20  (end >= 90d before today 2026-06-28)

## Decision rule (frozen)
SUBMIT iff: full-window bridge net oos_sharpe >= 0.5 AND both IS and OOS halves > 0
(no sign-flip) AND max_drawdown within -20% rail AND trades >= 50 AND reproducible.
If 0.3 <= net < 0.5 with both-halves+ and dd ok: submit ONLY as disclosed operator-
floor candidate. Else NO-SUB.
