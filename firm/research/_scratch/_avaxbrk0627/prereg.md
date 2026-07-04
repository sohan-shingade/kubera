# Pre-registration — AVAX channel-breakout continuation (2026-06-27)

**Theme:** breakout / volatility (NOT momentum, NOT residual-momentum, NOT calendar — clears last-3 rotation: memecplx=momentum, altresmom x2=residmom).
**Market:** AVAX-PERP on Hyperliquid (single name; not in last-3 markets, which were meme basket / alt basket).

**Claim (one sentence):** AVAX-PERP price breaking its trailing N-hour high/low continues in the breakout direction over the next ~2–3 days; a two-sided, vol-targeted Donchian-channel breakout earns net-of-fees OOS Sharpe > 0.5.

**Mechanism:** AVAX is a high-beta single mid-cap L1 perp whose marginal price-setter on a breakout is attention/momentum retail (CT narrative waves, trend-followers) that adds to a move over days rather than in one efficient jump. The cohort that would fade the overshoot is capacity-constrained PER NAME: AVAX has limited cheap borrowable spot float (staked/locked supply, lumpy large holders), so shorting the breakout means paying persistently wide perp funding while the trend runs, and inventory risk on a single thin mid-cap is high. That limit-to-arbitrage lets a confirmed channel break under-react and persist. Two-sided (long up-breaks, short down-breaks) so it is NOT AVAX-long beta.

**Why persists:** capacity / limits-to-arbitrage — single mid-cap alt, expensive & lumpy borrow, funding cost to carry a fade; plus behavioral momentum-herding by retail. Not arbed away because the per-name capacity is too small for the large basis desks to bother.

**Pre-registered variants: 3.** Formation/channel lookback ∈ {240, 336, 480} h. ALL other params frozen: vol_window=336h, target_daily_vol=0.006, rebalance/decide every 8h, exit = opposite-channel break or sign flip (always-in once triggered, two-sided). Pick the IS-best lookback; report its OOS. related_signals_tried = 3 (honest).

**Pre-registered OOS window (frozen before data):**
- IS:  2023-11-01 → 2025-06-30
- OOS: 2025-07-01 → 2026-03-29  (≥90d before today 2026-06-27; AVAX candles run to 2026-06-10)

**Decision rule:** submit ONLY if bridge OOS-window net-of-fees rf-adj Sharpe > 0.3 AND the IS half is also positive (no front-load mirage) AND trades_count ≥ 50 over OOS. Else no-sub.
