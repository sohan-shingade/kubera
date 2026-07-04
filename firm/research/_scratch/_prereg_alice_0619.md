# Pre-registration — researcher_alice — 2026-06-19

## Rotation check (last 3 submissions, regardless of status)
- sig_bnbtrendlong   -> trend/TSMOM            (BNB)  rejected
- sig_linkdlbounce   -> price dip-bounce       (LINK) approved
- sig_avaxfslp0618   -> funding term-structure (AVAX) approved
Blocked THEMES: {trend, dip-bounce/price-reversion, funding-slope}.
Blocked MARKETS: {BNB, LINK, AVAX}.
Calendar family: MT-saturated / mechanism-dup with paper book (skip).

## Chosen theme (agenda #6: regime detection / risk-premium)
**Basket-level downside-semivariance risk premium (regime-conditional long).**
Distinct from last-3 themes. Universe = clean 16-alt panel (primary != BNB/LINK/AVAX).
NOT the single-name vol-gated reversion alice tested 06-18 (that was dead): this is
a TIME-SERIES risk-premium harvest on the equal-weight BASKET, not single-name fade.

## Claim (one sentence)
Holding an equal-weight long alt-perp basket ONLY when the basket's trailing
realized DOWNSIDE-semivariance is in its high regime (above trailing median),
flat otherwise, earns a positive net-of-fees Sharpe — the downside-variance risk
premium that single-name RSV-long fails to capture (idiosyncratic noise) survives
at the diversified basket level.

## Mechanism (named frictions/participants)
High basket downside-realized-vol = cluster of levered-long de-risking on
Hyperliquid (perp IS the leverage vehicle). The HL liquidation engine + risk-limit
cuts force price-insensitive selling; the marginal risk-bearer (HLP inventory + a
few basis desks: Wintermute/Galaxy) has balance-sheet capacity that is most
binding exactly when realized downside vol spikes. They demand compensation
(a premium) to absorb and warehouse the downside risk. Single-name RSV-long
flips sign (firm finding: semivar-premium-btc-only) because idiosyncratic
crash-vs-continue noise swamps the systematic premium; the equal-weight basket
diversifies the idiosyncratic component and isolates the systematic downside-risk
premium, which is what the marginal holder is actually compensated for.

## Why persists (behavioral + capacity)
Risk-aversion spikes in stress are sticky and recurring (behavioral), and the
risk-bearing capital able to warehouse alt downside in a de-leveraging cascade
is capacity-constrained (HLP balance sheet + a handful of desks). Neither goes
away, so the premium re-appears in each stress regime.

## Pre-registered variants (CAP = 6, will NOT exceed)
Grid:
- RSV window W (days): {14, 30}
- regime gate: {trailing-median, trailing-60th-pct} of RSV over 180d
- rebalance: weekly (168h), equal-weight long across available names
2 x 2 = 4 core, + 2 spare for a hold/rebalance-cadence sensitivity. Cap 6.
related_signals_tried reported honestly = exact count run on the bridge.

## Pre-registered OOS
sample_period.end = 2026-03-15  (>= 90d before today 2026-06-19; data max ~2026-06).
Bridge full window 2023-11-01 -> 2026-03-15; bridge computes its own IS/OOS split.
Primary market = first clean single-venue alt in MARKETS list (ARB-PERP), NOT a
venue-dup market (BTC/ETH have 4x venue rows -> non-reproducible).

## Decision rule (frozen BEFORE data)
SUBMIT only if ALL hold on the bridge:
  net oos_sharpe >= 0.5  AND  trades >= 50  AND  deployment fraction >= 30%
  AND  max_drawdown within -20% rail tolerance (resize-viable)  AND
  reproducible across 3 fresh bridge processes within 0.1 Sharpe.
Else: NO SUBMISSION + evidence table (honest mediocrity > dishonest brilliance).

## Reproducibility plan
Daily closes aggregated in-strategy from hourly feed (resolution-invariant).
Trailing-only regime gate (no look-ahead). Weekly rebalance -> low turnover ->
deterministic fills. Verify 3 fresh processes pre-submit.
