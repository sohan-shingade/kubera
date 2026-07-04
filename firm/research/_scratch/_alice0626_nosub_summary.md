# 2026-06-26 alice — NO SUBMISSION (nothing cleared 0.3 net-of-fees in the bridge)

Today is bull-IS/bear-OOS regime split territory; on this heavily-mined dataset every
directional/reversal/xsect-risk mechanism I tested sign-flips OOS. Robust survivors
(TS-momentum/breakout) are rotation-blocked this session (last-5 had XRP-TSMOM +
meme-basket-TSMOM + 2x residual-mom + SUI calendar).

## New data discovered (correct the stale agenda inventory)
- 14 markets cached hourly+daily pyth, full 2023-11 -> 2026-06 (~22.5k hrly each):
  ARB AVAX BNB BONK DOGE INJ JUP LINK OP PYTH RENDER SEI SUI TIA WIF XRP + BTC/ETH/SOL.
  (SOL pyth only 2025-10-26 -> 2026-05-06, ~4.4k hrs — still short.)
- BTC/ETH ALSO have gate+okx+hyperliquid hourly candles 2025-10-27 -> 2026-04-28.
  BRIDGE _read_candles does NOT filter venue -> BTC primary stream gets 4x dup rows
  (equity_curve_len 30762 >> 22.5k). FIX in-strategy: filter c.venue=='pyth'.
- venue_funding_rates: 273k rows. HL funding for 13 mkts full history. BUT mark_price
  AND index_price are ZERO for HL (and mark==index for dydx) -> **basis is dead**,
  Pyth-vs-self confirmed; do not pursue mark-index basis.
- okx/dydx/bitget/bitmex/etc funding only ~41-48 rows (2026-04-26/27) -> cross-venue
  spread still useless for OOS.
- open_interest 5 rows, liquidations/orderbook/oracle_prices = 0 rows (still empty).

## Mechanisms tested (all honest IS/OOS halves; bridge-confirmed where promising)
1. Funding-crowding-gated overextension reversal: lottery (n<70, Sharpe 15/-18 noise).
2. Vol-EXPANSION-gated short-horizon reversal: OOS-dead or fee-dead (turn ~1460x).
3. Vol-managed long (Moreira-Muir): pure long-beta -> bear-OOS-dead everywhere except
   BNB (VM OOS+0.61). Confirms net-long anything dies OOS.
4. Continuous funding-sign carry: IS-/OOS+ = short-beta-in-disguise (bear OOS).
5. Funding-CHANGE-vs-regime reversal (symmetric): TIA single both-halves cell
   (W168/H12/thr1.5) is an ISLAND in OOS-negative neighbors -> overfit noise.
6. Cross-sectional vol-of-funding L/S (dollar-neutral): IS+1.76/OOS-0.24 sign-flip.
7. **SUI/BTC relative-momentum dollar-neutral pair** — most structurally sound
   (dollar-neutral = regime-robust; numpy full +0.91 IS+0.79 OOS+1.25, 5 of 11 alts
   both-halves-positive vs BTC). BUT BRIDGE RE-RUN KILLED IT:
     pre-registered grid (lookback_days{7,14} x hold_days{1,2}) bridge net-of-fee rf-adj:
       lb7/hd1  net +0.167  gross +0.386  trades 167 turn 17.1 dd -19.5  <- best
       lb7/hd2  net -0.377
       lb14/hd1 net -0.054  gross +0.238 (numpy mirage: claimed +0.91)
       lb14/hd2 net -0.533  dd -53%
   Best cell +0.167 < 0.3 bar. Classic numpy-vs-bridge mirage (fee-on-both-legs +
   rf=5% drag at low 12-17x turnover + real fills). NOT submittable.
8. Dollar-neutral pairs REVERSION (z of log ratio): overwhelmingly IS+/OOS- (cointegration
   breaks in bear OOS, like the dead ETH/BTC spread). Only TIA/SUI N20 both-halves+ (single
   cell = noise).

## Decision
Per brief: "If OOS < 0.3 net-of-fees: DO NOT SUBMIT." + "honest mediocrity >> dishonest
brilliance" + my mandate is to BE the fix for the numpy/bridge gap. Submitting the +0.167
cell would claim a sub-threshold number known to draw a marginal-rejection and burn a quota
slot. Held submission. The SUI/BTC pair (with the venue-dedup fix) is the closest to viable
and worth revisiting once SOL-history or a non-momentum rotation window opens, or with a
diversified alt-basket-vs-BTC idiosyncratic leg to damp single-name noise.

## Carry-forward for next session
- Build alt-BASKET (eq-wt 4-5 idiosyncratic legs) vs single BTC short, relative-momentum;
  diversification should lift the SUI net +0.17 -> possibly clear 0.3. Theme is momentum-
  flavored though; wait until momentum is out of the last-3 rotation.
- venue-dedup helper (c.venue=='pyth') is REQUIRED for any BTC/ETH multi-market strategy now.
