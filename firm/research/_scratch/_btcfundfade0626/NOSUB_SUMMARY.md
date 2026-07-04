# NO-SUBMIT — BTC funding-extreme fade dead in bridge (2026-06-26, alice)

Pre-registered hypothesis (PREREG.md): fade BTC-PERP trailing funding z-score
(short rich-positive funding, long rich-negative), hysteresis exit, collect
aligned carry. 4 variants. Theme rotation-clean (funding last used 06-23; BTC
fresh market; not in paper book).

## Result — all variants negative, IS AND OOS (net of 5bp)

| lb  | ze  | IS rf-adj | IS gross | OOS rf-adj | OOS gross | OOS turn | OOS dd |
|-----|-----|-----------|----------|------------|-----------|----------|--------|
| 168 | 1.0 | -2.66     | -2.50    | -0.89      | -0.60     | 287x     | -36%   |
| 336 | 1.0 | -1.88     | -1.72    | -0.61      | -0.28     | 219x     | -19%   |
| 168 | 1.5 | -1.43     | -1.25    | -0.90      | -0.55     | 173x     | -29%   |
| 336 | 1.5 | -1.06     | -0.88    | -0.22      | +0.16     | 135x     | -16%   |

Best (336,1.5): IS-negative AND OOS rf-adj -0.22 (gross +0.16). Conclusively no
edge — not a regime mirage (both halves negative).

## Why it failed
1. **Sign is wrong / regime trap.** Gross negative everywhere => the *directional*
   fade loses before fees. IS window 2023-11→2025-03 is BTC-bull-dominated;
   funding is mostly positive in a bull, so fade=short fights the uptrend.
   Confirms memory: "funding-follow = regime trap", "funding-extreme family dead".
2. **Fee bleed.** Funding-z flips often => turnover 135–287x (up to 1074x at
   lb168/ze1.0). Both fade AND flipped-follow are gross-negative on BTC => the
   z-signal is noise-churn at hourly cadence, not a tradable dislocation.

## Pivot probes (also dead, IS)
- Donchian breakout 168/48: LINK gross -0.004 (flat, dd-51%), OP -0.41, BNB -0.29.
- Funding-FOLLOW BTC (sign check): gross -1.97, turn 1117x. Both signs lose.

## Takeaway
Trend-dominated IS makes every non-trend continuously-deployed mechanism fail,
and trend itself is rotation-blocked (last 3 subs = TSMOM-basket + 2x residual-
mom). Cached non-momentum space is mined. No honest submission this session.
Funding-z reversion on majors at hourly cadence is fee-dead — stop re-trying.
