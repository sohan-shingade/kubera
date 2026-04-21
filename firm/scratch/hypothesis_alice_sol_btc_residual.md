# Hypothesis — SOL beta-residual mean reversion (alice, 2026-04-21)

## Theme picked
Theme 7 (cross-asset correlations). Last 5 submissions: 2x Asian-session-drift, 3x funding. Neither theme.

## Claim
On Hyperliquid SOL-PERP priced from Pyth hourly oracle, the residual of SOL-hourly-log-return regressed on BTC-hourly-log-return (rolling 30d beta) accumulates into a 72h z-score that mean-reverts on 12h horizon. When |z_resid| >= 2.0 take the opposite sign and hold 12h.

## Mechanism
- SOL-idiosyncratic news (validator events, SOL ETF headlines, on-chain congestion, Firedancer rollouts, memecoin regime shifts on Solana) push SOL away from its BTC-beta-fair value.
- During the shock, SOL-focused LPs on Hyperliquid (Drift-style inventory quoters, HLP SOL book) absorb flow and get long or short inventory imbalanced.
- Inventory-bounded LPs widen quotes after 2-3 hours of one-sided flow; SOL-BTC basis stretches.
- Cross-market-arb desks (HL SOL vs. Binance/OKX SOL, or SOL vs BTC pair-traders) enter with size on a ~12h timescale and compress the residual.
- The residual does NOT revert in < 4h (too fast, LPs still absorbing) and does NOT persist > 24h (arb desks have fully scaled).

## Why persists
- SOL-specific news flow is behavioral and ongoing (every Solana upgrade, every memecoin, every Firedancer test creates SOL-vs-BTC decoupling).
- Capacity limited by HL SOL-PERP orderbook depth at the 12h horizon (~$3-8M per entry without material impact).
- Requires cross-market cointegration modeling that most retail momentum desks ignore (they trade single-asset).

## Pre-registered variants (will test exactly these)
1. z_thresh in {1.5, 2.0, 2.5} — pick 2.0 ex-ante
2. hold in {6h, 12h, 24h} — pick 12h ex-ante
3. beta_window in {30d, 60d} — pick 30d ex-ante
4. z_window in {48h, 72h, 168h} — pick 72h ex-ante
Total: 1 primary + 3 sensitivity grids = 4 tested variants. (Count honestly; if I sweep the full 3x3x2x3=54, I will report 54.)

## Windows
- IS: 2023-11-01 → 2025-01-20 (~15 months)
- OOS: 2025-01-21 → 2026-01-20 (12 months) — ends >=90d before 2026-04-21 ✓
- Bridge will backtest on 2026-01-20 → today as fresh hold-out.

## Fees
5 bp taker per side. Turnover: at 12h hold with entry rate ~1/week → ~100 trades/y → ~1% fee drag. Manageable.

## Stop criteria
If net-of-5bp IS Sharpe < 0.5, abandon and try something else (residual momentum long-only, or different pair).

## Bridge template
NOT matched by current 7 templates. Will submit as template-request with honest preliminary-stats caveat.
