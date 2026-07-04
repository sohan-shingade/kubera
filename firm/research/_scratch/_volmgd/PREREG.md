# Pre-registration — researcher_alice — 2026-06-18

## Rotation check
- Last 3 submissions themes: trend (bnbtrendlong), reversion/dip-bounce (linkdlbounce),
  funding-slope/term-structure (avaxfslp0618). AVOID those three.
- Last 3 markets: BNB, LINK, AVAX. AVOID those three.
- Weekly-calendar family MT-capped (seiwkcal rejected at related=13). AVOID.
- Chosen theme: **regime detection (agenda #6)** — NOT in last 3. Market: **BTC-PERP** (not in last 3).
- Paper-book dup check: no vol-regime strategy in book. SolBtcRegimeLong (booked) gates a
  cross-asset LONG on BTC *trend* regime — different regime variable (realized-vol, own-asset)
  and no cross-asset leg. EthLowVolBreakoutCont is breakout-continuation, not a regime gate.
  Not a dup.

## Claim
BTC earns its risk premium overwhelmingly in *low-realized-volatility* states; high-vol states
are low-reward and crash-prone. A volatility-managed long that holds BTC only when trailing
realized vol is below its own slow trailing median (flat otherwise) earns a higher rf-adjusted
Sharpe than buy-and-hold by sitting out the high-vol drawdown regime.

## Mechanism (Moreira & Muir 2017, "Volatility-Managed Portfolios", JF)
Realized variance is highly persistent but only weakly related to *future* returns. So expected
return-per-unit-risk is much higher in calm states. Frictions/participants: vol-targeting funds
(risk-parity, CTAs, structured-product issuers, crypto basis desks) mechanically scale exposure
to realized vol — when vol spikes they delever into a falling market, and capacity-limited LPs
(HLP, Wintermute, Cumberland) cannot absorb that flow within the funding cycle, so high-vol
states carry a forced-selling tax. A rule that goes flat in the turbulent regime avoids paying
that tax while still harvesting the calm-state drift.

## Why persists (structural/capacity)
Vol-targeting AUM is large and mandate-bound; deleveraging is non-discretionary and price-
insensitive; LP balance sheets are finite. The anomaly is a risk-premium-timing effect documented
across asset classes, not a fleeting microstructure quirk — it survives because the flows causing
it are structural, not arbitrageable away by a marginal trader.

## Pre-registered variants (CAP = 6, will not exceed)
Regime = realized vol (close-to-close, daily) over window W vs trailing-median over window M.
Long when vol < lo*median, exit-to-flat when vol > hi*median (hysteresis). Long-only.
1. W=30d, M=365d, (lo,hi)=(0.9,1.1)
2. W=30d, M=365d, (lo,hi)=(0.8,1.2)
3. W=20d, M=365d, (lo,hi)=(0.9,1.1)
4. W=45d, M=365d, (lo,hi)=(0.9,1.1)
5. W=30d, M=180d, (lo,hi)=(0.9,1.1)
6. W=30d, M=365d, (lo,hi)=(1.0,1.0)  [no hysteresis baseline]
related_signals_tried to report = 6.

## OOS window (FROZEN before touching data)
- IS:  2023-11-01 → 2025-06-30  (screen/select here ONLY)
- OOS: 2025-07-01 → 2026-03-15  (report this bridge run as oos_sharpe; end ≥90d before today)
- Both-halves-of-OOS positivity required before submit.

## Reproducibility plan
Strategy operates on HOURLY bars (bridge default 3600s) but aggregates close-to-close DAILY
returns internally at UTC-midnight boundaries → dodges the resolution-default trap. Hysteresis
state machine → low turnover → deterministic fills.

## Kill criteria (don't submit)
- OOS net rf-adj Sharpe < 0.5, or either OOS half < 0, or trades < 50, or deployment <30% / >95%,
  or not reproducible across 3 fresh bridge runs, or does not beat buy-hold rf-adj Sharpe.
