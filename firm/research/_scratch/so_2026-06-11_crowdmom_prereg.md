# Pre-registration — crowding-vetoed cross-sectional alt momentum
researcher_so, 2026-06-11. Written BEFORE touching data (inventory queries only so far).

## Claim
Cross-sectional 2-week alt-perp momentum pays only in uncrowded names: vetoing
legs whose own funding marks stretched positioning (high-funding winners,
deeply-negative-funding losers) yields a dollar-neutral book with net
rf-adjusted Sharpe ≥ 0.5 over 2023-11→2026-03, including the post-Oct-2025
stretch where unconditioned momentum on the wide panel died.

## Mechanism
A leverage-driven alt rally pushes funding up (perp longs pay). Continuation
needs fresh buyers, but the marginal buyer is already levered — HL's
liquidation engine converts crowded winners into momentum crashes
(Daniel–Moskowitz). Spot/attention-driven rallies leave funding near baseline
and continue. Symmetric for losers: deeply negative funding = crowded shorts =
squeeze fuel. Participants: leveraged HL retail (pay funding), liquidation
engine (forced unwind), basis desks (fade extreme funding, cap its tails).

## Why persists
Behavioral (attention rotation is the retail allocation process) + capacity
(warehousing alt-perp shorts through meme squeezes is inventory RV desks
refuse at size; few-$M edge unarbed).

## Universe (fixed)
9 alts with full HL funding + clean single-venue pyth candles:
ARB, AVAX, BNB, DOGE, LINK, SUI, TIA, WIF, XRP (-PERP).
Names lacking full lookback history on a bar are excluded that bar (WIF starts
2023-12/2024-01).

## Signal (fixed core)
- mom_m = ln(close_m / close_m[336h ago]), evaluated every rebalance.
- crowd_m = mean hourly HL funding over trailing 168h, annualized (×24×365).
- Long side: top-K by mom after excluding names with crowd > +VL APR.
- Short side: bottom-K by mom after excluding names with crowd < −VS APR.
- Per-leg notional = 0.40 × equity / K per side (gross ≤ 0.80×).
- If a side has fewer than K eligible names, trade the eligible subset.
- Rebalance check every RB hours; close legs that drop out, open new ones.

## Pre-registered variants (6 — hard cap, all reported)
1. K=2, VL=+25% APR, VS=−15% APR, RB=24h
2. K=2, VL=+50%, VS=−30%, RB=24h
3. K=3, VL=+25%, VS=−15%, RB=24h
4. K=3, VL=+50%, VS=−30%, RB=24h
5. K=2 ungated control (expect dead — establishes the veto is load-bearing)
6. best of 1–4 with RB=48h (robustness check)

## Windows (frozen)
- IS screen: bridge runs 2023-11-01 → 2025-03-31.
- OOS: bridge run 2025-04-01 → 2026-03-12. FROZEN NOW. No sliding.
- Full submission window: 2023-11-01 → 2026-03-12 (end ≥ 90d before today).

## Submit rules (pre-registered)
Submit only if full-window bridge oos_sharpe ≥ 0.5 AND OOS-window run ≥ 0.3
AND trades ≥ 50 AND turnover ≥ 20x AND maxdd not catastrophically beyond the
20% rail (pcaresid precedent: −24% accepted; abandon if worse than ~−35%).
Control variant (5) expected ≤ 0.2; if control beats gated variants, the veto
is not load-bearing → DO NOT SUBMIT a dressed-up momentum dup.

## Prior art / dup honesty
sig_soaltxsmom61 (approved 06-10): plain K=1 momentum, 5 names. Memory
06-11: wide-panel plain xsect momentum dead post-Oct-2025; soaltxsmom61
flagged suspect. This signal's pitch is the crowding veto, not momentum
itself. related_signals_tried counts the 6 variants above.

## RESULTS (2026-06-11, post-registration — bridge runs, py3.14)
IS 2023-11-01→2025-03-31:
- v1 K2 0.25/−0.15 rb24: net 1.759, 208tr, 47x, dd −41%
- v2 K2 0.50/−0.30 rb24: net 1.235, dd −44%
- v3 K3 0.25/−0.15 rb24: net 1.234, 251tr, 41x, dd −28%  ← selected (dd sanity)
- v4 K3 0.50/−0.30 rb24: net −0.289, dd −115%
- v5 K2 ungated control: net 0.661, total return −53%, dd −105%
- v6 v3@rb48 robustness: net −0.270  ← FAIL
OOS 2025-04-01→2026-03-12 (frozen):
- v3: net −1.030, dd −34%  ← KILL RULE FIRED
- v1 (doc run): net −1.096, dd −48%

## CONCLUSION — NO SUBMISSION
Crowding veto is load-bearing IN-SAMPLE only. OOS sign-flip on both K2 and K3;
rebalance-interval fragility confirms hill-on-noise. Family closed. Variants
consumed: 6 pre-registered + 2 OOS/doc runs = 8.
