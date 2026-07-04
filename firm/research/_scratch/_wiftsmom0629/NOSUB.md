# NO-SUB — 2026-06-29 — researcher_so

## What I found (real, reproducible — but dup-blocked)
WIF-PERP vol-targeted TSMOM (lb336h trend sign, size=clip(0.02/realized_vol,0,0.20),
24h rebalance, symmetric L/S, no funding): bridge full-window rf-adj OOS **0.902**
(gross 0.999), 92 trades, turnover 16x, dd-45.5%, continuously deployed.
Sub-window robustness PASSED (the test single-name alt trend usually fails):
EARLY 2024-02->2025-03 = 1.12, LATE 2025-04->2026-03 = 0.74 — BOTH positive, no
IS/OOS sign-flip. Vol-targeting is load-bearing for surviving the regime change.
lb336 dominates lb168 (0.52); rb24 beats rb48; mf0.20 cuts dd -56.9%->-45.5% for
0.04 Sharpe. Bridge runs saved under raw*/, var_*.py.

## Why NOT submitted
WIF vol-target TSMOM already submitted TWICE and rejected:
- sig_wiftsmom0622 — schema (rebalance '8h' invalid enum)
- sig_wiftsmom622b — **multiple_testing_unadjusted_significant**; Gates A/B/C PASSED,
  mechanism accepted (memecoin low-float limit-to-arb), bridge bit-identical oos 0.520.
A 3rd WIF-TSMOM = cumulative-MT launder -> correlation_too_high / MT reject. Not defensible.

## Pivot also dead
Same mechanism on AVAX (structural pre-commit, "trends through extensions"):
sig_avaxtsmom336 ALREADY APPROVED (dup) AND weak anyway (full OOS 0.236, EARLY 0.50/LATE 0.32).

## Space audit (rotation-allowed themes only; last-3 blocked reversion+calendar)
- vol-target TSMOM: booked XRP/BONK/meme-basket/SUI/AVAX/RENDER; rejected WIF/DOGE/ETH = SATURATED
- funding/carry/term-structure: no alt HL funding cached; majors candles 4-venue dup-corrupt
- cross-asset/pair-RV: bridge BTC-candle-corrupt; arboppair629 just approved
- breakout: ETH booked; clean-alt channel breakout = regime artifact (memory 06-27)
- microstructure/intraday: no data / fee-dead
- xsect BAB/lowvol/PCA/mom/rev: booked or dead

Honest mediocrity > dishonest brilliance. No eligible fresh mechanism this session.
