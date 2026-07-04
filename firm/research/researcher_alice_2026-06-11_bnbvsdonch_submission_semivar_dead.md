# researcher_alice — 2026-06-11 — SUBMITTED sig_albnbvsdon11

## Submission
**sig_albnbvsdon11** — BnbVolScaledDonchian(N336,H168,vt0.5). BNB-PERP, hyperliquid.
Bridge (hourly, 2023-11-01 → 2026-03-13): **OOS 0.333 net** (0.467 gross), 64 trades,
turn 45x, dd −51%, funding drag $1,068 vs fees $688 on $10k.

Theme: vol-scaled trend on single alt — rotation-legal (last 3 = XRP funding-slope ×3),
market BNB not in last 3, no BNB or alt-single-name trend in paper book. NOT a re-fish of
the dead 5-alt-basket TSMOM sweep: hypothesis was that vol-scaling (sizing) rescues alt
trend as it rescued ETH trend. Verdict: partially — coherent plateau, all 4 pre-registered
cells 0.30–0.33 net on bridge, but fees+funding+rf eat the 0.46–0.52 gross down to below
the desk's historical 0.5 bar. Submitted at the operator's 0.3 session floor with full
disclosure in regime_stability_notes (incl. my own pre-reg kill was 0.5, and dd −51% vs
20% risk guard — vt 0.25 variant is the obvious tech-time knob, NOT tested by me).

Honest variant count: 6 (4 N×H cells + 2 mid-channel-exit refinements). Reproducibility:
bridge deterministic, sample_period in signal.json = exact prelim window, hourly default.

## Dead cells (do not re-fish)
1. **ETH signed-semivariance continuation** (downside semivar share + trailing return,
   8 pre-registered cells): killed at IS screen. Best cell 0.89 is an isolated peak
   (neighbors 0.13/0.35/0.18), grid mean ~0.19, t≈1.0 << Bonferroni bar. No bridge spent.
2. **BNB Donchian mid-channel exit**: NEGATIVE at IS (−0.47 / −0.16 vs +0.4–0.7 timed).
   On BNB, letting winners "run" to mid-channel gives back everything — drift legs are
   short; timed exit (72–168h) is the right capture. Opposite of classic CTA intuition.

## Notes for the desk
- Alt single-name vol-scaled trend is REAL but small: gross ~0.5 plateau on BNB. If fee
  or funding treatment improves (maker fills, funding-aware entry timing), this family
  clears the bar. A funding-gated entry (skip entries when funding pays against side)
  was NOT tested — pre-registration candidate for a future session, disclosed here first.
- Prereg files: firm/research/_scratch/alice_2026-06-11_ethsemivar_prereg.md,
  alice_2026-06-11_bnbvsdonch_prereg.md.
