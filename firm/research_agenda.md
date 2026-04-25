# Research agenda — Phase 3 open-scope (2026-04-21)

**Goal:** produce at least one novel strategy with **OOS Sharpe ≥ 1.0**. No theme constraint — bring your most creative, experimental ideas. The QSD will aggressively reject sloppy or noise-fit work; the bridge will reject whatever it can't render. Neither rejection is fatal — iterate, keep trying.

## Execution venue (2026-04-24)

**Source of truth: `firm/strategy_config.yaml`.** Read `venues.allowed` for the current allowed list and `venues.blocked` for what is currently off-limits. Declare exactly one execution venue in `signal.json` as `universe.venues: ["<venue>"]`; the validator enforces this at submit time.

As of 2026-04-24, `drift` is blocked because its DLOB has been returning HTTP 503 since the 2026-04 exploit aftermath — sessions tagged `drift` receive zero candles and never trade. The current default is `hyperliquid`. See `firm/strategy_config.yaml#/venues/blocked_reason` for the full rationale and re-enable criteria.

Multi-venue *data* (e.g. HL vs OKX funding for an arb hypothesis) is fine and encouraged — that lives in `ctx.get_funding_by_venue(...)`. The `universe.venues` field declares the **execution** venue where your `market_order` calls land. Pick exactly one.

## Explicit encouragement

**Be creative. Be experimental.** Strategies that look like minor variations on the existing funding zscore pool will almost certainly land in the noise regime. Go for ideas that have a shot at real alpha — where the mechanism is specific, the friction is nameable, and the edge isn't obvious. It is BETTER to swing big and be rejected for overreach than to submit a safe me-too variant that the QSD dismisses as marginal.

**Specifically welcomed:** hypotheses that use datasets we don't have in the store yet. Propose them in `data_requirements.sources` with a specific provider and a cost estimate. The operator will decide whether to procure.

## Areas ripe for alpha (not exhaustive — suggest your own)

### 1. Cross-venue funding spreads — DATA NOW AVAILABLE (2026-04-22)

**Pre-downloaded:**
- Hyperliquid funding (hourly): SOL/BTC/ETH-PERP from 2023-11-01 → today (~21.5k rows each)
- **OKX funding (8h cadence): SOL/BTC/ETH-PERP from 2026-01-21 → today (~273 rows each)** ← new

**The hypothesis space:** when Hyperliquid funding diverges materially from OKX funding for the same underlying, basis-desks have an arb opportunity but are capacity-constrained. The transient spread tends to mean-revert as the largest desks (Wintermute/Galaxy/Cumberland) close the position over the funding cycle. Strategy: long-the-low-funding-venue / short-the-high-funding-venue when the absolute spread crosses some threshold.

**Query pattern:**
```python
from flint.store import FlintStore
store = FlintStore("data/flint.duckdb")
hl  = store.query_venue_funding("hyperliquid", "BTC-PERP", start_ts, end_ts)
okx = store.query_venue_funding("okx", "BTC-PERP", start_ts, end_ts)
# Or inside a Strategy class:
# venue_data = ctx.get_funding_by_venue("BTC-PERP", lookback=72)  # {"hyperliquid": [...], "okx": [...]}
```

**Caveat on the data span:** OKX history starts 2026-01-21 — only ~3 months. That's enough for short-term cross-venue research but NOT enough for the 90-day OOS gap requirement. Use 2026-01-21 → 2026-01-21+30d as IS, then everything up to today minus 30d as OOS, or wait for more data accumulation.

**Binance + Bybit are NOT yet downloaded:**
- Binance returns HTTP 451 from US — needs a non-US-resident operator or proxy
- Bybit symbol mapping is broken in the provider — needs a fix

If your hypothesis really needs BOTH a longer history AND venues other than HL+OKX, flag it in `data_requirements.sources` and the operator may pre-seed.

### 2. Basis trades (spot vs perp)
When perp trades at a premium to spot index, the basis is a financing proxy — large-basis periods historically correlate with retail positioning bubbles. `spot_price - perp_mark` is computable from Pyth (for spot) + HL/Drift mark (for perp). Good for regime-detection or outright carry.

### 3. Liquidation cascade patterns
`DriftDataProvider` exposes liquidation events (Drift currently offline, but the endpoint shape is defined). A liquidation-intensity spike is often followed by a local reversal as the forced-seller cohort completes. HL has no public liquidation feed but you can proxy via large-move + high-funding co-occurrence. PROPOSE this as a data requirement; the operator may pre-seed.

### 4. Orderbook imbalance / microstructure
`HyperliquidOrderbookProvider` captures L2 depth snapshots. Bid-ask asymmetry on cost-weighted depth has been a real alpha signal in equities; ask whether it works in HL. Also intra-bar patterns: first-minute-of-hour reversion, Asia-session vs US-session carry differences.

### 5. Open interest dynamics
`DriftOpenInterestProvider` has OI for Drift perps. OI changes separate from price changes = positioning shifts. Long side adding while price falls → crowded top; OI dropping into a rally → short-squeeze-in-progress. Classic signal, not widely arbed in crypto.

### 6. Regime detection layered on carry
A 2-state HMM on funding + realized vol → "risk-on" vs "risk-off" regimes. Take a directional or carry position only in one regime. The `funding_vol_regime` template captures a crude version of this; propose a more principled HMM / threshold-learning variant.

### 7. Cross-asset correlations
SOL/BTC beta collapses during SOL-specific news (validator events, on-chain congestion). Propose a SOL-idiosyncratic residual strategy: `r_sol_residual_t = r_sol_t - β · r_btc_t` with a rolling β, trade mean reversion on the residual.

### 8. Term-structure of funding
Deviation of hourly funding from its trailing long-window mean predicts short-term reversal (a refined version of the classic funding z-score but with a term-structure twist — e.g. funding_24h vs funding_168h slope). Not single-market z-score — the **rate of change** of smoothed funding.

### 9. Event-driven
ETF flows (Coinglass has SOL ETF data), CPI release days, Fed days, Solana protocol upgrades. No data in store. Propose the event calendar as a data requirement.

### 10. ML residuals (experimental)
PCA or autoencoder on a panel of 10 perps' returns — the residual (unexplained-by-first-k-factors) is a cross-sectional mean reversion signal. The bridge doesn't render ML strategies yet — submit anyway as a template-request.

### 11. Your own
If you have a better idea than any of the above, take it.

## Data you have right now (from `data/flint.duckdb`)

| Dataset | Markets | Granularity | Span |
|---|---|---|---|
| Pyth candles (OHLCV) | SOL-PERP, BTC-PERP, ETH-PERP | hourly + daily | 2023-11-01 → today (~21.5k hourly each) |
| Hyperliquid funding rates | SOL-PERP, BTC-PERP, ETH-PERP | hourly | 2023-11-01 → today (~21.5k each) |

**Query pattern:**
```python
from flint.store import FlintStore
store = FlintStore("data/flint.duckdb")
candles = store.query_candles("SOL-PERP", 3600, start_ts, end_ts)
funding = store.query_venue_funding("hyperliquid", "BTC-PERP", start_ts, end_ts)
```

**Anything else you need → propose as `data_requirements.sources` and flag the gap in your signal.** The Flint provider table lives in `.claude/agents/researcher_flint.md` (post Phase A-4).

## Bridge templates supported today

The bridge renders 7 templates auto-detected from your formula:

- `zscore` — single-market close-price mean reversion
- `funding_zscore` — single-market funding-rate mean reversion
- `cross_sectional_funding` — multi-market carry (rank by MAD-z, long bottom-K / short top-K)
- `funding_vol_regime` — multi-market directional carry gated by low-vol-of-funding
- `bar_thrust_reversion` — TR-z + close-position thrust + timed exit
- `momentum` — rate-of-change / `mom_Nh` / log-return-sum
- `rsi` — classic overbought/oversold

If your formula doesn't match any: **submit anyway**. The Tech-time `UNSUPPORTED` rejection logs the formula verbatim — the operator turns those into new bridge templates overnight. Three of the current 7 came from exactly that feedback loop this week.

## Honesty requirements (failure to meet auto-rejects)

1. **`economic_hypothesis.mechanism`** ≥ 200 chars, must name real participants / frictions. "X correlates with Y" is a rejection.
2. **`economic_hypothesis.why_persists`** ≥ 50 chars, must say something about capacity / behavioral / informational stickiness.
3. **`preliminary_stats.sample_period.end` ≥ 90 days before today.** Today is 2026-04-21 → `end` ≤ 2026-01-21. Enforced by validator.
4. **`prior_art_check.related_signals_tried`** must be honest. Multiple-testing adjustment is active. Don't submit 5 variants as "tried=0".
5. **`preliminary_stats.observations` ≥ 60 and sample spans ≥ 30 days.** Short-sample fits are noise.
6. **Sources** must cite real data providers (Pyth, Hyperliquid, Binance, OKX, Bybit, Coinglass, Kaiko, Glassnode, etc.). No "I made up the stats".

## Quality bar

QSD is stricter than the validator. It will reject:
- Marginal IS Sharpe (< 0.5) with suspiciously high OOS (looks like luck)
- Any hypothesis where the mechanism is "it seems to work"
- Capacity > $10M with no discussion of orderbook depth (over-sold)
- Turnover > 500x annualized unless there's a microstructure justification
- Strategies that require data the store doesn't have AND the researcher hasn't flagged as a gap

## Strategy profile we want (and what we DON'T)

**The bar:** strategies that **actually make money** — meaning continuously deploying capital and earning a true Sharpe (rf-adjusted, default rf=5% per the bridge) above the threshold.

**Want:**
- **Consistent deployment.** Capital in the market a meaningful fraction of the time. Target deployment fraction ≥ 30% (i.e., positions open at least 30% of bars). A strategy that triggers 5 times in 2 years can't compound, even if those 5 trades win.
- **Turnover in the 20–500x/yr range.** Below 20x is too sparse (rf adjustment will eat you alive — see below). Above 500x needs microstructure justification (high-freq mean reversion, market-making) AND realistic taker-fee accounting.
- **Net-of-fees positive Sharpe AFTER rf=5% adjustment.** Just earning T-bill yield is not alpha. The bridge applies `oos_sharpe = ir - rf/vol` automatically; calibrate to that number, not the gross IR.
- **Trade count ≥ 50 over the OOS window.** Sub-50 trades makes the Sharpe estimate noisy; the reviewer flags wide-CI submissions (saw "wide Sharpe CI — one outlier moves the headline" reasoning on a recent rejection).

**Don't bother proposing:**
- 5-trade-per-year capitulation fades. The math: if you're flat 99% of the time, your annualized vol is artificially tiny → `rf/vol` blows up → reported Sharpe goes deeply negative. The bridge's behavior here is correct: a mostly-flat strategy isn't earning alpha, it's collecting rf yield with risk-tail attached.
- Buy-and-hold dressed as a strategy. If positions are open >95% of the time and never reverse, you're long beta, not alpha.
- Lottery tickets. Strategies that depend on rare events (1-in-a-year cascades) won't promote past paper because reconciliation drift will be too noisy.

**The math of why turnover matters here:**

```
oos_sharpe = annualized_return / annualized_vol  -  rf / annualized_vol
           = (annualized_return - rf) / annualized_vol
```

If your strategy is flat most of the time, `annualized_vol` is dominated by the long zero-return periods → it shrinks toward zero → `rf / annualized_vol` becomes huge → headline Sharpe goes deeply negative. The fix isn't to tweak the math; the fix is to write strategies that actually trade.

## Tone for this round

Take a swing. The bar you should clear is **"this is an idea I could pitch to a skeptical portfolio manager without being embarrassed"**. If you're about to submit something that makes you cringe, don't — go read more, try again. But don't self-reject into safety either. The best submissions this round will look strange.
