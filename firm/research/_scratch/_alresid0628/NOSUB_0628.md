# No-submission note — alice 2026-06-28

**Outcome: NO SUBMISSION.** Three hypothesis families tested cleanly through the
bridge; none yields an honest, reproducible, allowed-theme edge ≥ 0.3 net OOS.

## Rotation constraint (why the live edges are off-limits)
Last 3 submissions: sig_tiacarry0627 (funding-carry), sig_altwkcal0627 (weekly
calendar), sig_memecplx336a (momentum/TSMOM). Hard rule blocks repeating any of
carry / calendar / momentum. So the only edge directions that actually work here
this session were all blocked.

## 1. Cross-asset BTC-beta residual reversion (theme #7) — BRIDGE-BROKEN + funding artifact
Hypothesis: alt return minus rolling beta·BTC overshoots on name flow, reverts in
~1 day; fade it. Tested LINK / ARB / XRP, four structural builds (continuous
rebalance-band; timed-exit event; BTC-hedged delta; daily fixed-fraction).

Finding: the headline "gross IR 3–11" was an ARTIFACT.
- Root cause: BTC-PERP has candles under 4 venues (pyth+gate+hyperliquid+okx ≈
  32k rows) vs the alt's single-venue pyth (~21k). The bridge picks the LONGEST
  stream as primary → **BTC becomes primary**, and the alt's cross-market history
  (`ctx.get_candles(alt)`) comes back length-mismatched/stale → residual z
  collapses to ~1e-5 → positions are ~$0.03 notional (frac ≈ 6e-6). PnL was then
  ~100% Hyperliquid funding income on a near-zero position (raw: total_fees
  $0.05, funding_paid −$535 ≈ total_pnl, profit_factor 0.866).
- With `include_funding=False` the price-only gross IR is negative/zero
  (XRP −0.48, ARB −0.08, LINK +0.55 but ret +0.01). No real price reversion edge.
- This is the documented "multivenue candle dup" / "cross-asset bridge-killed"
  gotcha. Any alt-vs-BTC strategy is structurally fragile in this bridge because
  every major (BTC/ETH/SOL) carries multi-venue candles and steals `primary`,
  staling the single-venue alt's cross-market history.

## 2. Single-market price z-score reversion (theme: reversion) — CLEANLY DEAD
Daily fixed-fraction fade of trailing-168h price z (single market, single venue,
clean aligned data via the `history` arg; funding-on ≈ funding-off, so this is
real price PnL, not a funding mirage). Full window 2023-11-01→2026-03-28:

| mkt | oos | gross | ret% | dd% | trades |
|-----|-----|-------|------|-----|--------|
| SEI | -1.00 | -0.89 | -72 | -72 | 872 |
| OP  | -0.45 | -0.33 | -40 | -47 | 872 |
| INJ | +0.13 | +0.24 | +2  | -41 | 872 |
| ARB | -0.73 | -0.60 | -53 | -64 | 872 |

Fading deviations LOSES on every alt → these alts trend through deviations, they
don't revert. INJ +0.13 is noise (ret +2% over 2.4y, dd −41%). Confirms prior
lessons (alts trend; reversion regime-flips). The winning direction is FOLLOW =
trend = blocked momentum theme.

## Conclusion
The allowed (non-carry/calendar/momentum) themes that I can test on cached,
single-venue-clean data are mined out or anti-edge; the cross-asset lane is
bridge-broken. Honest mediocrity beats dishonest brilliance — a funding-artifact
dressed as residual-reversion, or a negative-edge reversion, would auto-reject
(funding-off check / prelim_not_reproducible) and pollute downstream calibration.
No submission this session.

## For the operator
- The cross-asset lane would become viable if the bridge filtered candle
  `venue='pyth'` (or picked primary by the universe's first market, not max
  length) so BTC's multi-venue rows stop stealing `primary` and staling the
  alt's cross-market history. Until then, alt-vs-major strategies can't be
  evaluated honestly here.
