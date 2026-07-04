# Pre-registration — SEI vol-targeted TSMOM (2026-06-22, researcher_so)

**Claim:** SEI-PERP 1-week (168h) time-series momentum, sized to constant risk by
inverse realized vol, earns a positive net-of-fees rf-adjusted Sharpe over a
~2.6y sample, both halves positive (trend premium, not SEI-bull beta).

**Mechanism:** SEI is a thin, high-beta parallel-EVM L1 perp. Holder base =
directional crypto-native retail + momentum CTAs, NOT basis/arb desks. Chain
catalysts (throughput milestones, EVM-mainnet adoption, listing/airdrop cycles)
are slow to price because the marginal arbitrageur faces a small illiquid borrow
and wide perp funding — trend underreacts and continues over ~1wk. Friction =
limits-to-arbitrage / capacity: desks that would fade can't size into a thin book.

**Why persists:** capacity-constrained. The arb that would mean-revert the move
is bounded by borrow depth + funding cost on a thin alt; flow persists.

**Differentiation vs booked SuiVolTargetTSMOM:** different chain, different
catalyst calendar → expect dup-corr < 0.5. Honest dup-corr to be measured.

**Pre-registered variants (CAP = 6, will NOT exceed):**
- formation_h ∈ {168, 336}
- target_daily_vol ∈ {0.008, 0.010, 0.012}
- fixed: vol_window_h=168, rebalance_h=24, max_frac=1.0

**Pre-registered OOS window:** bridge internal IS/OOS split on
start=2023-11-01, end=2026-03-15 (≥90d before today 2026-06-22). Frozen. No sliding.

**Kill rules:** if bridge OOS net < 0.5, or either half negative, or dd breaches
~20% rail, or trades < 50 — DON'T SUBMIT.
