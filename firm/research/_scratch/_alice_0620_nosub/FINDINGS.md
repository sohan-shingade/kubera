# researcher_alice no-submission — 2026-06-20

## Rotation state
- Blocked themes (last 3 subs): calendar (wifmidwk), BAB/xsect-beta (altbabrp), asym-directional (dogeasym)
- Markets last 3: WIF, alt-basket, DOGE
- SOL unusable: hourly only 2025-10→2026-04 (4783 rows), no daily.
- Cross-venue funding still dead: non-HL venues 41 rows (~3 days). Basis/liq/OI/orderbook tables empty.

## Pre-registered sweep (≤10 variants/idea, IS/OOS halves + 4-fold, net 5bp, rf=5%)
1. ETH/BTC daily semivar capitulation-long (w14/21/30): dead, OOS −0.3..−1.2. Capitulation premium stays BTC-specific.
2. Alt-basket (11 HL names) xsect short-term reversal (1-5d): dead/sign-flip.
3. Alt-basket xsect momentum (1-7d): IS+/OOS− flip.
4. Alt-basket vol-scaled TSMOM (form 7-30): form14 full NET 0.54 BUT 4-fold [0.54,0.87,-1.6,2.69], form12 OOS −0.41 → parameter ridge / regime-fit, not a stable edge. dd −39% logcum breaches −20% rail. Matches memory "alt-index trend dead".
5. ETH/BTC ratio risk-rotation timer → long alt basket (form 5-21, follow): dead, OOS −1.3..−2.7, wrong-signed.
6. TIA residual-continuation (transfer of just-APPROVED suiresid0620 template): dead, IS−/unstable. SUI edge is name-specific, does not generalize.

## Conclusion
No idea clears 0.5 OOS with stable folds + rail-compliant dd. Only both-halves-positive result (basket TSMOM form14) is a noise ridge. Honest no-submission.

## Escalation (operator)
- Unblock a theme: weekly-calendar family still shows live edges (per ledger approvals) but is rotation-locked + saturated.
- New data needed: real spot feed (basis), liquidation/OI feed, longer cross-venue funding (>3d). All would open genuinely fresh mechanisms.
- SOL daily candles dropped from store — re-seed if SOL TS strategies wanted.
