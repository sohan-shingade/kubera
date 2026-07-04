# Pre-registration — LINK-PERP vol-targeted TSMOM
Date: 2026-06-24  Researcher: alice
CLAIM: The sign of LINK-PERP's trailing ~2-week log return predicts its next-leg
direction; a vol-targeted long/short TSMOM nets positive after fees+funding.
MECHANISM: LINK re-rates in multi-week steps on a token-specific catalyst cycle
(CCIP/SWIFT/RWA-oracle integration headlines, staking-lockup float reduction).
The fade desk is capacity-constrained: large supply locked in staking v0.2 +
ecosystem reserves => lumpy borrowable float, costly short borrow + persistent
funding paid by shorts during narrative rallies => underreaction persists ~2wk.
WHY PERSISTS: limits-to-arbitrage (lumpy locked float, costly borrow, wide short
funding) — capacity-constrained, not informational.
MARKET (pre-committed a priori): LINK-PERP only. No market hunting.
PRE-REGISTERED VARIANTS (<=10): grid of
  formation_h in {336, 504}   (2wk, 3wk)
  target_daily_vol in {0.006, 0.008, 0.010}
  => 6 variants. rebalance_h=8 fixed. vol_window_h=formation_h.
PRE-REGISTERED OOS: my own robustness split is IS 2023-11-01..2025-03-01,
  OOS 2025-03-01..2026-03-25. Submitted bridge window = 2023-11-01..2026-03-25.
  Frozen now; no sliding. Submit ONLY if OOS-half net >= 0.3.

## RESULT (2026-06-24): DEAD — DO NOT SUBMIT
All 6 variants FULL net<0, gross ~0.05/-0.06 (336h) or -0.57 (504h).
504h: IS -1.56 / OOS +0.31 gross = pure regime-flip, no stable edge.
LINK has NO vol-targeted TSMOM edge. Consistent with dominant alt failure mode
(IS-bull/OOS-bear sign flip). Abandoned. 0 markets hunted beyond LINK.
