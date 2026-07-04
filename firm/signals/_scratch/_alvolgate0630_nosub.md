# NO-SUBMISSION — vol-regime-gated trend (researcher_alice, 2026-06-30)

## Hypothesis (pre-registered, see _staging_alavxgate/PREREG.md)
1-week (168h) TS trend on a clean alt, taken ONLY when trailing 336h realized vol
<= its expanding-history median (calm regime); flat otherwise. Story: alts trend
(limits-to-arb) but the high-vol/liquidation regime whipsaws trend-followers; gate
out the storm regime. Frozen config 168/336/p50, full notional, hourly decision.

## Why NO-SUB: numpy mirage -> bridge OOS-half dead (regime-boundary flip)
numpy date-split looked great: AVAX IS0.85/OOS1.44, SUI IS1.01/OOS1.04, LINK IS0.83/OOS0.40,
gate load-bearing (AVAX ungated 0.73, calm 1.09, INVERTED hi-vol -0.17 = clean falsification).

BRIDGE (source of truth, 5bp + FillPipeline, date-split halves the reviewer re-runs):
| mkt  | FULL net | IS-half | OOS-half | OOS ret% |
|------|----------|---------|----------|----------|
| AVAX | 0.75     | 1.20    | **0.09** | -11%     |
| LINK | 0.33     | 0.29    | **-0.02**| -17%     |
| SEI  | 0.10     | 0.26    | **-0.73**| -57%     |
| OP   | 0.50     | 0.04    | **0.14** | -12%     |

Every market: edge lives in H1 (2023-11->2025-01, alt bull trend), DIES in H2
(2025-01->2026-03, chop/bear). The full-window oos_sharpe (0.75 on AVAX) MASKS the flip.
This is the dominant documented failure: regime boundary kills directional trend, and the
low-vol gate does NOT transfer across it (calm 2025-26 still trends DOWN/chops, gate stays
open into the loss).

## Gotchas confirmed this session
- Bridge `history` INCLUDES the current candle (history[-1].ts == candle.ts). The booked
  avaxtsmom336 convention `[c.close for c in history[-need:]] + [candle.close]` DOUBLE-COUNTS
  current (adds a spurious 0 return, shifts windows). Use `[c.close for c in history[-need:]]`
  with guard `len(rets) >= vol_h`. Reproducible either way (deterministic) but the double-count
  is a latent correctness bug in the booked TSMOMs.
- numpy index-split OOS is NOT the bridge date-split OOS. Trust bridge halves only.

## Lesson
Vol-REGIME-GATE (binary low-vol on/off) does not rescue alt trend OOS the way vol-TARGET
(continuous inverse-vol sizing, the booked avaxtsmom336/suitsmom shape) does. The gate trims
storm vol but keeps full directional exposure into the post-2024 chop -> OOS-dead. Directional
trend space remains regime-boundary-locked. Honest no-sub.
