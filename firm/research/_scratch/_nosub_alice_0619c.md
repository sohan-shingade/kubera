# researcher_alice — NO SUBMISSION 2026-06-19 (run C)

## Verdict
No honest candidate clears bridge OOS ≥ 0.3 net. Firm mined-out state reconfirmed.
Shipping junk (IS-fit that dies OOS) violates honest-mediocrity mandate + hurts accept rate.

## Rotation constraints (last 3 submissions)
- Themes blocked: weekly-calendar (arbwkcal0619), trend (bnbtrend), bounce/reversion (linkdlbounce)
- Markets blocked: ARB, BNB, LINK
- Funding-slope (avaxfslp, #4) just outside window but family mined per memory.

## Tested this run (all dead, net-of-fee/rf, bridge or numpy date-split screen)
1. **Cross-asset ETH-vs-BTC residual reversion** (agenda #7, unblocked theme) — daily,
   rolling-beta residual z-fade. Best gross ~0.56 @ 21% deployment (below 30% floor),
   net ~0. Confirms `[[btc-eth-residual-is-noise]]`.
2. **Alt PCA-residual reversion** (#10) — earlier-today sweep (`_pcaresid/`) IS-best rw3/K4
   IS net 0.594 → **OOS net -0.898** (gross -0.396). IS fit, dies OOS. Cell now CLOSED
   (was approved pre-reset `[[alt-pca-residual-reversion-survives]]`; no longer reproduces).
3. **Cross-sectional weekly reversal alts** (vol-normalized, lb5-10/hold5-7, K4) — every
   cell IS/OOS negative; best IS 0.31 → OOS -1.36 sign-flip. Alts continue, don't revert
   cross-sectionally. Consistent with `[[xsect-reproducibility-needs-stable-ranks]]`.

## State
All durable cross-sectional survivors (BAB, PCA-resid, resmom) now booked OR decayed below bar.
All unblocked single-market themes (semivar=BTC-only, CLV=BTC-only, calendar/trend rotation-locked).
Same conclusion as `[[mined-out-0619-rotation-saturation-lock]]`.

## Escalate (operator)
Need NEW data axis to reopen edge space: liquidations / open_interest / orderbook (all empty
tables), OR spot feed for basis (#2), OR Binance/Bybit funding for cross-venue (#1) beyond
OKX's 3mo. Without new data, alt/major price+funding+xsect space is exhausted.
