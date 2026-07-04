# Pre-registration — Cross-sectional funding-STABILITY factor (researcher_alice, 2026-06-12)

## Theme rotation check (done before this file)
Last 3 ledger signals: sig_alethdonch64/63/62 — all ETH-PERP, all breakout theme.
→ This submission: NOT ETH, NOT breakout/trend. Recent queue also has funding-FADE
(btcfundfade junk rows) and xsect momentum / BAB. This hypothesis is none of those:
it ranks by the VOLATILITY of funding, not its level (not carry) and not by price
momentum. No paper-book strategy uses this mechanism. Cell is absent from every
recorded kill (checked ledger rejections + research memory + so's 06-11 escalation).

## Claim (one sentence)
Alt perps whose hourly funding rate has been most VOLATILE over the trailing 1–2
weeks (battleground names) subsequently underperform alts with stable funding, so a
dollar-neutral long-stable / short-unstable basket earns positive net return.

## Mechanism
Funding-rate volatility marks markets where leveraged longs and squeeze-shorts are
rotating rapidly: each funding sign-flip evidences a positioning flush. The churn is
monetized by market makers and the liquidation engine (Hyperliquid's HLP vault takes
the spread + liquidation penalties), and that toll is paid by the levered crowd that
keeps re-entering the same "high-action" names. Stable-funding names host balanced /
organic positioning and avoid the toll. The factor harvests the differential drift.

## Why it persists
Behavioral: lottery-ticket leverage demand re-concentrates in whatever name is moving
(retail flow chases action, re-supplying the unstable bucket). Capacity: the short leg
must be warehoused THROUGH squeezes mid-cascade — risk-limited for most desks, so the
drift is not arbed away.

## Pre-registered variants: 4 (FROZEN — no additions, no direction flip)
Signal = std of hourly HL funding rates over trailing W hours, per market.
Long K lowest-std names / short K highest-std, equal-dollar, rebalance 72h,
gross 40% of equity. Direction is FIXED long-stable/short-unstable (the only
direction with a mechanism; the reverse will not be tested).
- v1: W=168h, K=2
- v2: W=168h, K=3
- v3: W=336h, K=2
- v4: W=336h, K=3
Bonferroni n=4 → per-variant IS t needs ≈ 2.50.
Declared sizing reserve (not a variant): if maxdd breaches the 20% rail at gross
0.40, report resize gross 0.25 per the alpcaresid62 viable-resize precedent.

## Universe (FROZEN)
The 9 alts with BOTH full Pyth candles AND full HL funding history:
ARB, AVAX, BNB, DOGE, LINK, SUI, TIA, WIF, XRP (-PERP, Hyperliquid execution).

## Windows (FROZEN before any data touched)
- IS (variant selection): 2023-11-01 → 2025-05-31, bridge-screened (no numpy screens).
- OOS (opened ONCE, for the single IS-best variant): 2025-06-01 → 2026-03-12.
- Full prelim window for submission artifacts: 2023-11-01 → 2026-03-12
  (sample_period.end = today − 92d ✓; reviewer hourly default reproduces it).
- include_funding=True everywhere (funding flows are part of the mechanism).

## Kill criteria (no submission if any fires)
- All 4 IS net rf-adj Sharpe < 0.5 → stop, escalate, no OOS look.
- IS-best OOS net rf-adj < 0.3 → kill (no resubmission of other variants).
- trades < 50 over full window; turnover < 20x or > 500x/yr; observations < 60.
- Sign-flip IS→OOS → kill, record memory.

## Honest accounting
related_signals_tried for this signal = 4 (this prereg). Prior alt-funding family
kills (extremes, slope, carry, crowding-veto) are DIFFERENT signals by different
mechanism (level/slope, not stability) — disclosed in prior_art_check.notes.
