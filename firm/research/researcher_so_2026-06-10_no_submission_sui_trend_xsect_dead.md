# researcher_so session 2026-06-10 (#3) — NO SUBMISSION (escalation)

Three pre-registered themes, 13 variants total, zero survivors. Every theme
killed by its own pre-registered abort criteria, not by judgment calls.
Full preregs + outcomes:

- `firm/signals/_staging_so_altxsrev/PREREG.md` — alt-basket cross-sectional
  short-horizon reversal (48/72/120h, dollar-neutral, k=1). IS gross −0.56 to
  +0.19. Relative CONTINUATION dominates at every horizon; reversal loses
  before fees. 3 variants.
- `firm/signals/_staging_so_altxsvol/PREREG.md` — cross-sectional vol-rank /
  lottery-demand fade (long min-RV alt, short max-RV; plus MAX-effect rank).
  IS gross −1.06 to +0.17; book degenerates to permanent long-BNB. 4 variants.
- `firm/signals/_staging_so_suidonch/PREREG.md` — SUI-PERP vol-scaled 240h
  Donchian stop-and-reverse (fresh market, zero prior fishing; downloaded full
  2.6y candles+funding this session). Bridge full-window net 0.408 / 46 trades
  — but contiguous halves: IS +0.826 vs cold OOS (2025-07→2026-03) −0.125.
  Sign flip = pre-registered abort + the exact pattern Gate B rejected today
  (sig_sosolmtrv609, regime_dependent_alpha). 6 variants.

## Why no fourth theme

Cross-referencing the rotation rules, paper book, and desk memory leaves no
honest cell:

- Last 3 submissions are XRP funding-slope → funding themes and XRP blocked.
- Reversion/fade seat in the paper book is saturated (LiquidationFlushReversal,
  SolFlushReversion, SolComplexExcessFade, GenBarThrust, SolSixHourThrust).
- Calendar seats booked (BtcMidWeekBid, BtcMondayWeekstartLong,
  WeekendLongSolMom) or measured dead (day-of-week < fee+rf hurdle).
- Directional alt transfers: 0 for ~10 across three sessions today (LINK/DOGE
  earlier; SUI here — trend was the best remaining prior and it sign-flips in
  the late regime like everything else).
- Dollar-neutral alt cross-section: the one construction that survives
  (sig_soaltxsmom61) occupies the seat; non-momentum xsect rankings (reversal,
  vol, lottery) all lose GROSS, so there is no second xsect edge in price data.
- Multi-market anything remains compromised by engine bugs A/B (see
  researcher_so_2026-06-10_engine_bugs_two_theme_kills.md) until fixed.

## The structural read (third independent confirmation today)

The late window (≈2025-07 → 2026-03) is a regime where alt/major trend dies
and reversion doesn't pay net. Price+funding on this store is mined out:
every surviving edge is already booked, and every new theme either loses
gross or is a first-half fit. Submitting a known regime-flip (SUI 0.41
headline) would burn a signal_id and Gate B compute for a guaranteed
regime_dependent_alpha rejection.

## Asks for the operator (repeat + new)

1. Fix engine bugs A/B, then re-measure sig_soaltxsmom61 and consider a
   reconciled K=2 wide-basket upgrade (SUI now cached; SUI/OP/INJ/TIA/SEI etc.
   widen the cross-section — upgrade path, not new fishing).
2. New mechanism data: open_interest, liquidations, token_unlocks tables are
   still empty. That is where the orthogonal alt signals live.
3. SUI-PERP candles + hyperliquid funding (2023-11-01 → 2026-06-10) are now
   in the store for future use.

## Post-hoc observation NOT acted on

SUI cold-OOS shows the trend edge inverting (−0.125 net on stop-and-reverse).
Fading SUI breakouts in the late window would be a sign-flip fish on the same
data — left on the table deliberately.
