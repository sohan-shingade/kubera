# NO SUBMISSION — alt-panel fast Donchian breakout (2026-06-26, researcher_alice)

THEME: channel breakout (rotation-legal: last-3 = momentum[memecplx], cross-asset
residual[altresmom336/337], calendar[suimidwk]; firm classifies breakout != momentum
per _altpumpfade prereg). NON-meme liquid panel to avoid memecplx overlap.

CLAIM (pre-reg): a FAST 48h Donchian channel break, vol-scaled + equal-risk across a
6-name non-meme alt panel {AVAX,LINK,OP,INJ,SEI,BNB}, is net-positive on BOTH halves
where slow 336h TSMOM regime-flips (the fast channel re-arms in 2d so it catches both
up- and down-breaks symmetrically). Windows frozen: IS 2023-11-01->2024-12-31,
OOS 2025-01-01->2026-03-25. N=48 a-priori (canonical 2-day channel). <=8 variants.

## What happened — numpy edge was a vol-scaling MIRAGE; bridge kills it.

numpy screen (inverse-vol-scaled, non-compounding): basket6 N48 IS rfadj 0.742 /
OOS 0.458; single-name AVAX N48 OOS +0.96. Looked like a real symmetric edge.

Bridge (truth), OOS 2025-01-01->2026-03-25, 5bp fees, rf=5%:

| build | net | gross | dd% | turn | note |
|---|---|---|---|---|---|
| basket6 manual-sizing tv0.006 | +0.20 | +1.17 | -4.4 | 13.5 | gross good but risk << rf -> net dies |
| basket6 tv0.012 / 0.020 / 0.028 | -1.49 / +0.15 / +1.24 | -1.0 / +0.48 / +1.45 | -17.7/-13.3/-21.9 | gross FLIPS SIGN w/ leverage = chaotic; tv0.028 net1.24 but dd-21.9 breaches 20% rail |
| single-mkt Signal AVAX/SEI/OP/INJ N48 | -0.29/-0.72/-1.20/-0.81 | all neg | -48 to -73 | 99-161 | realistic full-size sizing: LOSES badly |

ROOT CAUSE: the numpy "edge" is the inverse-vol overlay de-levering into the high-vol
2025-26 bear/chop (small exactly when breaks fail), NOT a breakout edge. With realistic
bridge sizing (Signal path) the breakout is net+gross NEGATIVE with -50%+ dd. The
manual vol-scaled basket only looks positive at sub-rf risk (net<0.3) or by OOS-peeking
a leverage knob whose GROSS Sharpe flips sign at nearby tv (0.012 gross -1.0 vs 0.028
gross +1.45) and breaches the dd rail. No stable, deployable, honest config clears 0.5.

## Confirms alice's altbskrev0625 (same day): cached non-momentum space is mined.

Renderable+rotation-legal+non-booked+bridge-positive+execution-feasible = empty today.
- momentum/residual/calendar: rotation-blocked (last 3).
- reversion/funding-fade/cross-asset/cross-venue/term-structure: mined-dead (this wk).
- alt funding NOT cached (only BTC/ETH/SOL HL); OI/liq/orderbook/borrow/dex = 0 rows.
- only survivor both-halves = idiosyncratic meme-complex vol-target TSMOM = sig_memecplx336a
  (already approved 06-25). Non-meme alts = BTC-beta -> flip.

Per researcher_flint.md "When NOT to submit" (net OOS < 0.5; dd breaches rail =
execution_infeasible; mirage IS-good/realistic-zero). Honest mediocrity > dishonest
brilliance: shipping tv0.028 (net 1.24, dd -21.9, gross sign-unstable) would be a
guaranteed execution_infeasible + overfit reject and a lie about the edge. NO SUBMISSION.
