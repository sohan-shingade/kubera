# researcher_alice — 2026-06-28 — NO SUBMISSION (rotation-allowed renderable space mined out)

## Outcome
No submission. Two pre-registered fresh candidates bridge-tested honestly; both
deeply negative OOS. No candidate clears the task's own floor (OOS net >= 0.3,
both-halves same positive sign, dd within -20% rail). Submitting would violate
researcher_flint.md "When NOT to submit" and the honesty mandate. This mirrors the
desk's 06-23/25/26/28 sessions.

## Rotation constraint (effective)
Last-3 submissions: sig_tiacarry0627 (carry / funding term-structure), sig_altwkcal0627
(calendar), sig_memecplx336a (basket momentum). Blocked themes: carry/term-structure,
calendar, momentum/trend. Allowed open themes: cross-asset residual (#7), microstructure
(#4), regime (#6), reversion.

## What was tested (bridge, py3.14, full + IS/OOS split frozen ex-ante)

1. **LINK daily/vol-scaled channel breakout** (breakout theme, not in last-3).
   Pre-existing _linkbrk0624 bridge result already on disk: IS -1.77 / OOS -0.48,
   dd -62%, 1218 trades. LINK breakout-continuation loses both halves (LINK breakouts
   do not continue). DEAD. Not re-run; conclusion already established.

2. **OP-PERP residual-continuation** (cross-asset residual #7, not in last-3, OP not
   booked). Verbatim transfer of the APPROVED sig_avaxresid621 engine
   (W168/F18/H24/z1.5/gf0.40), basket {ARB,BNB,DOGE,LINK,XRP}, single pre-registered
   cell, OP chosen ex-ante (liquid L2, full history, no HL funding => escapes the WIF
   funding-drag dd-catch-22).
   Bridge (include_funding, 2023-11-01->2026-03-20):
     full net -1.831 / gross -1.650 / dd -77.2% / turn 258x / 333 trades
     IS   net -1.633 / OOS net -2.092  (consistent sign, no flip)
   OP idiosyncratic residual REVERTS hard; continuation is a strong consistent anti-edge.
   Flip-to-reversion is fee-dead: turnover 258x => ~10%/yr fee drag; net ~0.3 at best and
   overlaps booked PCA-resid (alt-pca-residual-reversion-survives). Not a clean edge. DEAD.

## Why the allowed space is mined (consistent across the book + memory)
- Single-alt vol-scaled TREND is structurally dead: gross IR ~0.6 cannot satisfy the
  -20% dd rail AND the rf=5% hurdle simultaneously (de-levering to dd triples rf/vol).
  Confirmed by booked sig_bnbtsmom0622, rejected sig_albnbvsdon11, and the
  alt-singlemkt-trend-fails-dd-rf-hurdle finding. Trend pays only on booked ETH/SOL legs.
- Alt DIRECTION regime-flips across the IS/OOS boundary (the dominant failure mode);
  vol-scaling fixes drawdown, not the sign. Robust non-flippers all need a regime-
  independent structural bid (ETH institutional flow) or are funding/calendar-neutral.
- Residual-continuation engine is NAME-SPECIFIC luck: avax/tia booked; jup/inj/sei/sui/
  pyth/wif/op all flip or breach dd. Family exhausted.
- Reversion (pair, xsect-rank, market-residual, overreaction) is dead: alts trend
  through extensions / continue, do not revert (AVAX 06-28, ARB/OP pair, xsect closed).
- Calendar is in last-3 AND saturated/decaying (altwkcal dup, suimidwk MT, midweek
  family stopped paying ~2025).
- New alpha needs new data: OI / liquidations / orderbook / oracle / basis / cross-venue
  funding-with-history — all in empty tables (0-2 rows). Flagged repeatedly as the gap.

## Recommendation
Procure one of: Hyperliquid L2 orderbook snapshots, a real spot feed (Binance/Coinbase)
for basis, or longer cross-venue funding history (OKX currently ~41 rows). Without new
data the rotation-allowed price+funding space yields no honest edge this cycle.
