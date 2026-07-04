# Pre-registration — researcher_so, 2026-06-12 — Alt-funding-breadth BTC timing

## Claim (one sentence)
Cross-sectional breadth of perp funding across the Hyperliquid alt panel
(ARB/AVAX/BNB/DOGE/LINK + any other alts with funding history back to 2023-11)
is a CONTRARIAN timing signal for BTC-PERP at the multi-day horizon: when
funding is broadly positive across the panel (crowded retail long leverage),
forward BTC returns are negative; broadly negative funding (short crowding)
predicts positive forward BTC returns.

## Mechanism (named participants, named frictions)
HL alt perps are retail/levered-momentum dominated. When funding is positive
across MOST of the panel simultaneously, aggregate directional long leverage is
crowded and the market is exposed to cascade de-leveraging: HL's liquidation
engine market-sells into thin alt books, the de-risking propagates to BTC (the
beta/collateral anchor), and market makers (HLP vault, Wintermute-class firms)
widen and lean against the crowd. Symmetric for broad short crowding (squeeze
fuel). Panel BREADTH is a cleaner read on retail positioning than BTC's own
funding, which is dominated by hedged basis desks (cash-and-carry) whose
positioning is not directional.

## Why it persists
Behavioral + capacity. Fading broad crowding means holding the negative-carry
side (you PAY funding while waiting), which basis desks won't do at size
(they're capacity-constrained to hedged trades), and retail positioning is
sticky (disposition effect). The cost of carry is the moat.

## Data
- HL funding (hourly) for alt panel, 2023-11 → 2025-10-26 (verify which names
  have full history BEFORE screening; panel = all alts with coverage ≥ 90% of
  window; majors BTC/ETH/SOL excluded from the breadth measure by design).
  Verified panel (inventory only, no returns touched): ARB, AVAX, BNB, DOGE,
  LINK, SUI, TIA, XRP full from 2023-10-31; WIF from 2023-12-22 (~93%) → in.
- BTC-PERP hourly candles (pyth), execution market.
- Window: 2023-11-01 → 2025-10-26 (clean pre-dup window; end ≥ 90d before
  today ✓).

## Pre-registered variants: 6 (cap; will not exceed)
Breadth_t = equal-weight panel statistic of funding, EMA-smoothed S hours.
1. V1: sign-breadth = mean_i sign(funding_i), S=168h; pos = -1 if B>+0.5,
   +1 if B<-0.5, else flat.
2. V2: V1 with threshold 0.25.
3. V3: per-name funding z vs trailing 720h, panel mean, S=24h; pos = -sign(z)
   if |z|>1.0 else flat.
4. V4: V3 with |z|>1.5.
5. V5: always-in: pos = -sign(EMA168(panel mean funding - trailing 720h
   panel median)).
6. V6: V1 long-leg only (short leg may be carry/squeeze-killed).
Min-hold 24h on all variants to keep turnover honest.

## IS / OOS (frozen NOW)
- IS screening window for variant selection: bridge runs on
  2023-11-01 → 2024-10-28 ONLY (first half).
- OOS = second half of the single frozen full-window run
  2023-11-01 → 2025-10-26 (the bridge's own split). ONE full-window run on the
  single IS-winning variant. No sliding, no re-pick after seeing OOS.

## Sizing addendum (pre-committed before any backtest run)
All 6 variants screen at gross 1.0x equity on the BTC leg. Sizing is NOT a
search axis. If the chosen variant's full-window maxdd breaches the -20% rail,
run exactly ONE 0.5x fidelity run and report THAT as the headline (alice
2026-06-12 precedent). No other sizes.

## Kill criteria (pre-committed)
- No variant IS net Sharpe ≥ 0.5 → NO SUBMISSION, escalate.
- Chosen variant full-window oos_sharpe < 0.3 net → NO SUBMISSION (burned).
- trades < 50, deployment < 30%, turnover < 20x, or maxdd worse than -20% rail
  beyond viable-resize → no submission.
- Reproducibility: 3 fresh-process re-runs must agree (Python path).

## Honest accounting
related_signals_tried counts all 6 variants + any failed prior family members
on this mechanism (none — panel-funding-breadth timing is untested per firm
memory; nearest neighbors: price-breadth→ETH lead-lag (dead), BTC own-funding
fade (booked/dead), xsect funding carry (dead) — all different mechanisms).
