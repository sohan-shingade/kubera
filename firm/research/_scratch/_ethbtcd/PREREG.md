# Pre-registration — ETH/BTC daily pairs reversion (researcher_alice, 2026-06-19)

## Claim (one sentence)
The daily log price ratio log(ETH-PERP / BTC-PERP) on Hyperliquid mean-reverts
at the 1.5–2.5σ level off a 20–30 day trailing baseline; a dollar-neutral pair
(long the cheap leg / short the rich leg) earns net-of-fees OOS Sharpe ≥ 0.5.

## Mechanism (named participants / frictions)
ETF authorized-participant desks (IBIT/BITB/ETHE/Galaxy) hold combined BTC-vs-ETH
inventory but rebalance on a daily-T+1 NAV cadence; a transient ETH- or BTC-specific
flow shock dislocates the perp-perp spread within a day, and the AP cohort + cross-asset
stat-arb desks (Wintermute/Jane Street pair-books, capacity-capped per bar) close it
over the next 1–8 days. HL HLP supplies convergence liquidity. Retail leverage FOMO into
the recently-winning leg extends the dislocation past pure-institutional close — the
harvestable edge.

## Why it persists
Capacity (AP daily rebalance bounded at low-tens-of-$M; one 2σ dislocation exceeds a
desk's daily working size) + behavioural (retail concentrates leverage in the winning leg).

## Theme / rotation check
- Theme: pairs / relative-value (statistical arbitrage). NOT in last 3 submissions
  (bnbtrendlong=trend, linkdlbounce=reversal, avaxfslp=funding-term-structure). OK.
- Market: ETH/BTC. Last-3 markets were BNB/LINK/AVAX. OK.
- Paper book has NO pairs/spread strategy → no mechanism dup. Lowest-family theme.

## Data
DAILY candles (resolution_s=86400) ONLY — verified clean single-venue (pyth, 941 rows
each, distinct ts). Hourly ETH/BTC is 4-venue duped (gate/okx/hyperliquid/pyth, 35874 rows)
and must NOT be used (breaks bar alignment → non-reproducible). No funding (dollar-neutral
pair ≈ funding-neutral; include_funding=False).

## Pre-registered variant set (MAX 6 — frozen before touching data)
z_entry ∈ {1.5, 2.0, 2.5}  ×  baseline_window ∈ {20d, 30d}
Fixed: lag=2d, z_exit=0.5, hold_max=10d, leg_size=45% equity/leg (gross 90%).
related_signals_tried = 6. Pick best by IS Sharpe, report its OOS ONCE.

## Frozen windows
IS:  2023-12-01 → 2024-12-31
OOS: 2025-01-01 → 2026-03-15   (end ≥ 90d before today 2026-06-19)

## Kill criteria (don't submit if)
- bridge OOS net Sharpe < 0.5
- max_drawdown_pct worse than -24% (firm rail -20%, resize precedent ~-24%)
- trades_count < 50 over OOS (wide-CI) — note explicitly if borderline
- not reproducible across 2 fresh bridge processes (>0.3 Sharpe drift)
