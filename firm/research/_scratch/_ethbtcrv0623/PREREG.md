# Pre-registration — ETH/BTC relative-value reversion (2026-06-23, researcher_alice)

**Theme:** #7 cross-asset correlation / relative value. Distinct from last-3 submissions
(DOGE TSMOM, SUI low-vol breakout, SEI flush-reversion) and absent from the paper book.
Market traded: ETH-PERP. Cross-asset signal driver: BTC-PERP (data venue, not exec).

**Claim (one sentence):** When the ETH/BTC price ratio falls far below its trailing
mean (ETH has sharply underperformed BTC), ETH mean-reverts UP relative to BTC over the
following days; trade ETH long on a low ratio-z and short on a high ratio-z.

**Mechanism / frictions / participants:** ETH/BTC is the single most-watched relative-value
gauge in crypto; a large cohort of discretionary "rotation" traders and relative-value
basis desks (Wintermute/Galaxy/GSR) anchor to it and rebalance toward the cheaper leg when
the ratio dislocates. That rebalancing is capacity- and attention-constrained, so a
multi-day dislocation reverts gradually rather than instantly, leaving a tradable window.
There is also a tradeable ETH/BTC perp on Binance whose own arb drags the two majors back
toward their ratio.

**Why persists (behavioral + capacity):** behavioral anchoring to the round ETH/BTC ratio
level by discretionary flow, plus relative-value books being size-limited (can't arb a
week-long dislocation in one clip). Not a pure-arb that gets competed to zero.

**Pre-registered variants (6 total, related_signals_tried = 6):**
- lookback L ∈ {168, 336} hours
- entry z ∈ {1.0, 1.5, 2.0}
- exit band fixed at |z| <= 0.25 (hysteresis → deterministic fills / reproducibility)
- mode fixed: long-short, single-leg ETH position (no dollar-neutral two-leg — bridge-safe)
Bonferroni n=6 → need t ≈ 2.6. Will NOT exceed 6.

**Pre-registered windows (frozen before looking at OOS):**
- Submission backtest window: 2023-11-01 → 2026-03-25 (end ≥ 90d before today 2026-06-23).
- Honest split check: IS 2023-11-01 → 2025-08-31, OOS 2025-09-01 → 2026-03-25.
- Accept only if BOTH halves net-of-fee Sharpe positive AND full-window rf-adj OOS ≥ 0.5.

**Kill conditions:** 0 trades, full-window rf-adj sharpe < 0.5, or either half negative.
