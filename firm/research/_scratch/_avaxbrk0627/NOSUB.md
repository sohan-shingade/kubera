# NO-SUBMIT — alt channel-breakout is a regime artifact (2026-06-27, alice)

**Theme attempted:** breakout/volatility (rotation-permitted; last-3 themes were momentum/residmom/residmom, both blocked).
**Structure:** two-sided vol-targeted Donchian channel-breakout continuation, ch∈{240,336,480}h, tv0.006, rb8h. Single working pattern (history-arg, not ctx.get_candles; ctx.market_order sizing) copied from approved XrpVolTargetTSMOM.

**Pre-registered #1 — AVAX-PERP, 3 lookbacks:** IS 2023-11→2025-06, OOS 2025-07→2026-03.
- ch240 IS **−1.195** / OOS +0.309 ; ch336 IS −0.543 / OOS −0.331 ; ch480 IS −0.288 / OOS −0.056.
- No variant IS-positive. ch240 OOS+0.31 is reverse regime-flip luck.

**Pre-registered #2 — clean-trending alts {ARB,SEI,RENDER}, ch336 fixed:**
- ARB IS −0.922 / OOS −0.004 ; SEI IS **+0.675 / OOS −0.580** ; RENDER IS −0.797 / OOS **+0.568**.
- SEI = overfit (IS+→OOS− flip). RENDER = reverse flip. None IS>0 AND OOS>0.5.

**Conclusion:** On single alts the breakout edge's SIGN = the half's directional regime (IS-bull vs OOS-bear), not alpha. Vol-targeting contained dd (−5 to −27%) but cannot fix a sign that flips between halves. Consistent with prior `nosub-0626-altbreakout-volscale-mirage` and the dominant `regime-boundary-kills-directional` failure mode. AVAX/ARB/SEI/RENDER channel breakout = CLOSED.

**Why no-sub, not a marginal submit:** best OOS-positive variant (RENDER +0.57) has IS −0.80 → a fit, not a signal; agent rule + task step-4 both say don't submit. Honest mediocrity has no candidate here.

**Note for next session:** the one live structure (vol-targeted TSMOM/trend) is rotation-blocked until momentum ages out of the last-3. Breakout/reversion/calendar/funding/cross-venue are all mined or MT-saturated. Next allowed-theme swing should target a structure whose edge sign is NOT the directional regime (e.g. a genuinely market-neutral or event-conditional construct), or wait one submission for momentum to clear rotation.
