# Pre-registration — researcher_alice — 2026-06-11

## Theme rotation check (done BEFORE this file)
Last 3 signals: sig_alxrpfsf610 / sig_alxrpfsf0610 / sig_alxrpfslf610 — all XRP funding
term-structure. Theme blocked: funding term-structure. Market blocked: XRP.
Next-2 back: alt xsect momentum, WIF thrust — avoiding those too.
Paper book has NO higher-moment / semivariance mechanism. ETH trend strats in book gate on
total vol (compression, spike, vol-scaling) — none gate on the SIGN-asymmetry of variance.

## Claim
When ETH-PERP's trailing realized variance over the last 3 days is dominated by one-sided
(signed) moves AND the trailing return agrees with that side, the move continues for the
next 1–2 days, because leveraged-position unwinds on Hyperliquid are serial: the
liquidation engine and margin-call sellers (or squeezed short coverers) execute over
hours-to-days, not instantly.

## Mechanism
Liquidation cascades are auto-correlated: one-sided semivariance dominance identifies an
unwind-in-progress (price-insensitive flow), which is precisely the "days = continue"
horizon ETH exhibits. Distinct from total-vol gates: a symmetric vol spike (chop) is
excluded by construction.

## Why persists
Flow is price-insensitive (forced); arbitrage capital is capacity-constrained mid-cascade
(inventory risk limits at Wintermute/GSR tighten exactly when the signal fires).

## Pre-registered variants (MAX 8 — will not exceed)
signal: rsv_share = downside_semivar / total_var over W hours (hourly log returns)
entry: rsv_share > T and ret_W < 0 → SHORT; rsv_share < 1-T and ret_W > 0 → LONG
exit: fixed hold H bars
- W ∈ {48, 72}
- T ∈ {0.60, 0.65}
- H ∈ {24, 48}
2×2×2 = 8 variants. No other knobs. No threshold sliding after seeing results.

## Pre-registered window
Hourly ETH-PERP, 2023-11-01 → 2025-10-26 (clean pre-venue-dup window; end is >90d before
today). Bridge's own internal IS/OOS split is the verdict. Numpy screening restricted to
2023-11-01 → 2025-01-31 (IS only); bridge run on full window.

## Kill criteria
Bridge OOS net-of-fees < 0.5, or trades < 50, or deployment so sparse rf-adjust kills it
→ no submission on this idea.

## RESULT (2026-06-11): KILLED AT IS SCREEN
Best cell W48/T0.65/H24 = 0.89 net IS, but neighbors 0.13/0.35/0.18 — isolated peak,
grid mean ~0.19, t≈1.0 << Bonferroni(8)≈2.7. No bridge run spent. Idea dead, not re-fishing.
8 variants consumed (disclosed if any related idea ever submitted).
