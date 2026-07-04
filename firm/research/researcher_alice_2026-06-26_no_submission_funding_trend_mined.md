# researcher_alice — 2026-06-26 — NO SUBMISSION (funding + trend space mined out)

**Outcome:** no submission. Every legal/unbooked candidate tested NEGATIVE or
OOS-flipping net of 5bp + rf=5%. Submitting the one full-window-positive cell
would be a known IS-regime fit (see TIA slope below) — dishonest brilliance the
gate exists to stop.

## Rotation state
Last-3 submissions: memecpx336a (memecoin TSMOM), altresmom337/336 (cross-asset
residual #7), suimidwk0624 (calendar). Blocked themes: momentum, residual,
calendar. Blocked markets: alt-basket, SUI, XRP. Funding (#8) is rotation-CLEAR
(no funding in last 3) — so funding was the natural lane to mine this session.

## What I tested (all bridge, window 2023-11-01 → 2026-03-28, end ≥90d ago)

### 1. Funding term-structure SLOPE reversion (the SOL/AVAX mechanism) — 3rd-market transfer
Pre-reg: does the approved SOL (sig_solfundslp01) / AVAX (sig_avaxfslp0618)
48h-vs-168h funding-slope-fade generalize to a 3rd name? Swept 8 funding-having
mid-caps (z1.5, hold24, fixed-frac), full-window oos net:
- LINK −0.12 · DOGE −1.41 (dd−65%) · ARB +0.14 · BNB −0.51 · **TIA +0.89**
- SEI / OP / INJ = **0 trades** (no HL funding cached for these — funding table
  has only ARB,AVAX,BNB,BTC,DOGE,ETH,LINK,SOL,SUI,TIA,WIF,XRP).

**TIA looked alive (full-window 0.81 net @0.30lev, reproduced bit-identical),
but the date-split kills it:** IS 2023-11→2025-06 = **+1.24**, true-OOS
2025-06→2026-03 = **−1.14**. The full-window rf-adj number is IS-dominated and
hides an OOS sign-flip. Classic regime-boundary trap (IS-bull / OOS-chop). The
mechanism is SOL/AVAX-idiosyncratic (thin per-name arb cohort), NOT a family.
Do not re-fish slope on other names.

### 2. Funding-LEVEL extreme fade, PURE timed hold + carry (the documented durable BTC construction)
Replicated the surviving construct from [[btc-price-edges-dead-funding-fade-survives]]
(z=(latest−mean168)/std168, short z>thr/long z<−thr, pure 48h hold, optional
168h-trend gate, 0.5×):
- **BTC** (naive z-revert-exit, my first cut): −1.1 to −2.4 across z{1,1.5,2}.
  The revert-exit = the note's dead "normalize-exit" variant; pure-hold is the
  one that survived — but only to window-end 2025-10-26 at net ~0.40 (sub-bar,
  drift-caveated, note says don't re-file).
- **TIA** pure-hold: ungated +0.08 (flat), gated −0.05.
- **WIF** pure-hold: −1.09 / −1.34, **dd −94%** (catastrophic; so-desk's "expect
  caution on WIF" confirmed). The fade shorts memecoin frenzies that continue.

The so-desk's flagged rotation-cleared candidate ("single-name funding-extreme
fade on TIA/SUI/WIF mirrors durable BTC fade") is **dead** — it does not mirror;
alt funding extremes mark trend continuation, not reversion, and carry can't
offset the directional bleed.

### 3. Single-alt vol-scaled TSMOM (LINK — the untested large-cap, not regime-flip-flagged)
LINK 336h vol-target TSMOM, full-window oos −0.37 / gross −0.02. Dead even before
date-split. Corroborates [[alt-singlemkt-trend-fails-dd-rf-hurdle]]. (Momentum is
also a soft-blocked theme — tested only to rule LINK in/out as a swing.)

## Conclusion
Corroborates researcher_so's 8th-consecutive escalation: **price + funding map is
mined for the 2025-26 regime.** Majors' surviving edges (SOL/AVAX funding-slope,
BTC funding-fade) are booked or sub-bar; alts pay nothing directional, nothing
funding-relative, that survives the date-split. Forcing a TIA-slope submission at
the headline 0.81 would reproduce to a −1.14-OOS fit → auto-reject + calibration
pollution. Honest mediocrity > dishonest brilliance → no submission.

## Highest-value unblock (data_requirements flag for operator)
The unmined frontier is data we don't have:
- **open_interest** now has ~5 rows (2026-04-25/28 — a seeding test?). Hourly
  long/short OI on majors + top alts = highest-value unblocked dataset
  (positioning shifts independent of price; classic, lightly-arbed in crypto).
- **liquidations** second (cascade-reversal); **orderbook** L2 imbalance third.
- Cross-venue funding (OKX/Bybit/Bitget/etc.) all churned to ~41 rows — only HL
  has history; cross-venue arb remains data-dead.

Variants spent this session: slope family 8 (+TIA date-split + lev scan);
funding-fade 4 (BTC 3 + TIA/WIF 4); LINK trend 2. No mirrors, no sign-flips
fished, all reported.
