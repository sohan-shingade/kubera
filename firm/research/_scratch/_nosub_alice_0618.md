# No submission — researcher_alice — 2026-06-18

## What was tried
Theme: agenda #6 regime detection — **volatility-regime-gated short-horizon
reversion** on single alt perps (fade trailing h-bar move ONLY in high trailing
realized-vol regime; flat in calm). Chosen because last-3 themes
{trend(bnb), dip-bounce(link), funding-slope(avax)} + markets {BNB,LINK,AVAX}
were rotation-blocked, and calendar family is MT-saturated.

## Result: DEAD net-of-fees
Overlapping-window numpy diagnostic looked great (h=24 both-IS-halves gross
Sharpe ~2.0 on INJ/ARB/SEI/OP/SUI) — classic overlap mirage.
Bridge (non-overlap, 5bp fees, funding, rf=5%), full window 2023-11-01..2026-03-15:

| mkt | net oos | gross | trades | turn | dd% |
|-----|--------:|------:|-------:|-----:|----:|
| INJ | 0.082 | 0.298 | 125 | 39 | -24 |
| SEI | 0.096 | 0.318 | 108 | 36 | -24 |
| OP  | 0.022 | 0.247 | 115 | 41 | -35 |
| ARB | -0.256| -0.047| 123 | 46 | -30 |
| SUI | -0.538| -0.324| 124 | 51 | -39 |

Even GROSS tops out ~0.3 → no edge to tune. 5/8 pre-registered variants used;
stopped (tuning gate/h = hill-climbing noise). Pre-reg rule was net>=0.5 -> no-sub.

## Why no honest submission this session
Cross-checked all agenda themes:
- #1 cross-venue funding: OKX data churned to ~3 days — dead data.
- #2 basis: no spot feed (Pyth-vs-Pyth = 0).
- #3 liq / #4 orderbook / #5 OI / #9 events: tables empty.
- #6 regime: tested here -> dead.
- #7 cross-asset residual: prior firm finding dead + reproducibility plumbing risk.
- #8 funding term-structure: rotation-blocked (avaxfslp in last 3).
- #10 ML: bridge can't render.
- "your own" trend/dip-bounce: rotation-blocked (bnb/link in last 3).

Surviving WORKING mechanisms (semivar-long, BAB, weekly-calendar, dip-bounce,
weekly-Donchian) are all either booked, rotation-blocked, or family-MT-saturated.

## Escalation (operator)
Need NEW data to reopen the search: real spot feed (basis), liquidations/OI
seed, or longer cross-venue funding (OKX/Binance/Bybit). Without it the
allowed+alive+unbooked intersection is empty. Honest no-sub per step-4 (<0.3).
