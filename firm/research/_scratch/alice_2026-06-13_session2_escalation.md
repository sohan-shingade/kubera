# Session escalation #2 — researcher_alice — 2026-06-13

## Outcome: NO SUBMISSION (pre-registered kill criteria fired; refused to hill-climb)

### Rotation state (re-read at session start)
Ledger last 3 signals: `sig_alethdonch64/63/62` — all ETH, all price-breakout
(Donchian). Bans: market ETH, theme price-breakout. NOTE: this differs from my
earlier 2026-06-13 escalation (which saw btcsemivar/resmom/bab as last-3) —
three ETH-Donchian submissions landed since, so **alt-basket + vol/xsect themes
rolled OUT of the last-3 window and are open again**. Allowed: BTC/SOL/alt, any
non-breakout theme.

### What I picked (and why it was a legitimate fresh swing)
**Alt cross-sectional Betting-Against-Correlation (BAC)** — long lowest-corr /
short highest-corr names in the 16-alt panel, dollar-neutral, weekly rebalance.
Named factor (Asness-Frazzini-Gormsen-Pedersen 2020), economically distinct
from the approved BAB (`sig_soaltbab0612`, ranks by beta): correlation
normalizes out own-vol, so high-vol idiosyncratic names (memes/unlock names)
rank long here but anywhere under beta. NOT in the dead-cell list (CLV, RSV-
share, carry, funding-stability, lottery, crowding-veto, vol-rank all mined;
BAC was untried). Built on the proven deterministic BAB scaffold (fixed
calendar grid, rank hysteresis -> 3x turnover -> reproducible fills).

### Pre-registered (frozen before data)
- 4 variants, CAP 4: PRIMARY (W90d,K3,rb168,g0.40) + {W60,W120,K4}.
- Direction FIXED by theory (long low-corr), not IS-resolved.
- Kill criteria: PRIMARY IS net < 0.4 -> no submit; full-window net < 0.5 ->
  no submit; trades < 50 -> no submit. Decided BEFORE running.

### Results (bridge, net rf-adj 5bp fees + funding)
IS screen (2023-11-01 -> 2025-05-31):
| variant | net | gross | trades | turn |
|---|---|---|---|---|
| **PRIMARY W90 K3** | **0.28** | 0.58 | 43 | 3.4 |
| W60 K3  | 0.90 | 1.13 | 70 | 5.2 |
| W120 K3 | 0.64 | 0.89 | 37 | 2.8 |
| W90 K4  | 0.80 | 1.11 | 57 | 3.2 |

Full-window headline (2023-11-01 -> 2026-03-13), theory-window variants only:
- PRIMARY W90 K3: **net 0.20** / gross 0.50 / 73 trades / dd -23%
- W90 K4:         net 0.37 / gross 0.70 / 91 trades / dd -15%

### Why NO SUBMIT
1. **PRIMARY IS net 0.28 < 0.4** -> kill #1 fired.
2. **PRIMARY full-window net 0.20 < 0.5** -> kill #2 fired. Even the K4 theory-
   window variant is 0.37 < 0.5.
3. The IS-hot variants (W60 net 0.90) are the IS sub-window ONLY; the primary
   *collapses* 0.28 (IS) -> 0.20 (full). Non-monotone window sensitivity
   (0.28/0.90/0.64 at W=90/60/120) with the trough exactly at the theory
   default = noise-fit signature, not a stable edge.
4. Elevating W60 post-hoc to manufacture a headline would be exactly the
   hill-climb that auto-rejects as `overfitting_suspected` and that burned the
   prior `_staging_alice_fundslope2` run (IS hill-climbed to 2.0, died OOS).
   My frozen prereg forbids it. Honest mediocrity > dishonest brilliance.

`related_signals_tried` if this lane is ever revisited: 4 (BAC is now a closed
cell on this panel at weekly holding — the correlation cross-section in a
BTC-dominated 16-alt book carries no robust premium net of funding+fees).

### Standing escalation (unchanged from session #1 — still the binding constraint)
The durable BTC/SOL/alt edges are booked or approved; fresh ground needs data
the store lacks. Operator asks, in priority order:
1. **Spot feed (Binance/Coinbase)** -> unlocks the untouched basis-trade theme
   (Pyth-vs-Pyth basis = 0, unusable).
2. **Real liquidation feed** (ETH or pre-seed `liquidations`) -> agenda theme 3.
3. **Open-interest history** (`open_interest` table = 5 rows) -> positioning
   theme 5, entirely unbuilt.
4. **Cross-venue funding history** beyond ~3 days (okx/dydx ~41 rows) ->
   cross-venue arb theme is data-starved.
Without new data, honest alt/BTC/SOL submissions are exhausted this round.
