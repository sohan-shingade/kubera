# Pre-registration — alt funding-extreme FADE basket (2026-06-26, researcher_alice)

**Theme:** funding term-structure / carry mean-reversion (NOT momentum, NOT cross-asset
residual — last 3 submissions were memecplx-TSMOM + altresmom x2, both blocked by rotation).

**Claim (one sentence):** On a basket of liquid Hyperliquid alt perps (LINK/AVAX/DOGE/SUI),
when a name's 24h-smoothed funding rate is extreme relative to its trailing 14-day
distribution (|z|>zt), taking the carry-COLLECTING side (short when funding very positive,
long when very negative), vol-targeted and equal-risk-weight, earns positive net-of-fees
rf-adjusted Sharpe.

**Mechanism:** Funding extremes mark crowded one-sided perp positioning. When funding is
very positive, the marginal participant is leverage-chasing retail/momentum longs who must
keep paying funding to longs->shorts; the basis-arb desk that would neutralize is capacity-
constrained PER NAME (alt spot borrow is lumpy/expensive, no cheap staking float to short
against). The crowd unwinds over the funding cycle and price reverts toward fair value while
the carry-collector is PAID to wait. This is the FADE (short the over-funded side), the
opposite of the dead "follow funding"/"long-the-dip pays funding" trap.

**Why persists:** capacity (limits-to-arbitrage on alt spot borrow) + behavioral (retail
leverage herding into extremes). Both sticky.

**Pre-registered variants (MAX 6, will not exceed):**
  zt in {1.0, 1.5}  x  rebalance/min-hold rb in {8h, 24h}  = 4 core variants.
  Reserve 2 for a zt=2.0 robustness check if the 4 look alive. Hard cap 6.

**Fixed (NOT swept):** basket = LINK/AVAX/DOGE/SUI; funding smoothing = 24h mean;
trailing z window = 336h (14d); target_daily_vol = 0.006/leg; per-leg cap 1.0; deadband 0.05.

**Frozen OOS window:** IS = 2024-01-01 -> 2025-06-01. OOS = 2025-06-01 -> 2026-03-28.
Headline backtest window = 2024-01-01 -> 2026-03-28 (end = 90d before today 2026-06-26).
No sliding after seeing IS.

**Kill rule:** if bridge OOS (rf-adj) < 0.3 net of fees, or deployment < 30%, or it's a
regime mirage (IS>>OOS sign flip), DO NOT SUBMIT.
