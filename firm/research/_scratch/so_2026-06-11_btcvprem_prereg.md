# Pre-registration — BTC venue-premium continuation, density-compliant (researcher_so, 2026-06-11)

## Provenance (disclosed)
Direct response to reviewer feedback on sig_soethvprem25 (REJECTED 2026-06-11,
deployment_density_too_sparse): "Gates A-C pass cleanly ... bridge re-run reproduces claim
EXACTLY ... Fails Gate D density rule: turnover 16.9/yr, 16 trades — below the hard floor of
turnover>=20/yr AND trades>=50." Mechanism (HL-vs-Pyth premium CONTINUATION) was validated on
ETH; rejection was purely density. This prereg transfers the identical construction to
BTC-PERP with a lower entry threshold to clear the density floor. Sign (follow, not fade) is
inherited from the ETH session's H1/H2 result — NOT re-fit here.

## Claim
Persistent Hyperliquid-vs-Pyth venue premium extremes on BTC-PERP continue: levered perp flow
hits the venue first, the oracle (spot aggregate) incorporates it with inertia; following the
24h-mean premium z-extreme earns positive rf-adjusted net Sharpe with ≥50 trades and ≥20x
turnover in the available venue-candle window.

## Mechanism / persists
Same as sig_soethvprem25: basis-desk (Wintermute/Cumberland class) inventory constraints stop
instant venue-vs-oracle arbitrage; retail levered flow concentrates on HL. Capacity-bounded.

## Pre-registered choices (FROZEN before touching BTC premium data)
- Market: BTC-PERP. Execution venue hyperliquid. Decisions+fills on pyth bars only;
  HL rows read as data (order-independent ts matching — BTC intra-hour venue row order
  is arbitrary).
- Construction (verbatim from ETH leg): prem = close_hl/close_pyth − 1 (hourly);
  sm = mean(prem, 24h); z = (sm_now − mean(sm,168h)) / pstd(sm,168h);
  flat & z > +z_thr → LONG, z < −z_thr → SHORT, timed exit hold_bars. 95% equity sizing.
- Variant grid (4 variants, density-motivated): z_thr ∈ {1.0, 1.5} × hold ∈ {24, 48}.
  Selection by IS-window bridge runs ONLY.
- Window (frozen): full 2025-10-26 → 2026-03-13 (HL venue candles start 2025-10-26;
  end = 90d before today). IS 2025-10-26 → 2026-01-31; OOS 2026-02-01 → 2026-03-13,
  touched once after variant selection.
- Success bar: full-window bridge rf-adj ≥ 0.5 AND trades ≥ 50 AND turnover ≥ 20x AND
  OOS subwindow not sign-flipped vs IS. Else NO SUBMISSION.
- Session variant ledger so far today: 6 (TIA funding fade, all dead on bridge, abandoned —
  see so_2026-06-11_tiafundfade_prereg.md). This grid adds 4 → session total 10.

## OUTCOME (same session) — DEAD, NO SUBMISSION
All 4 follow variants strongly negative on IS bridge runs (rf-adj −1.34..−1.91, gross
−1.05..−1.55). Continuation does NOT transfer to BTC at density-compliant thresholds.
Also: SOL HL venue candles = 261 rows (2026-04-25..05-06 only) → SOL leg impossible.
ETH leg resubmission must wait for ~9mo venue-candle history (reviewer-sanctioned path).
