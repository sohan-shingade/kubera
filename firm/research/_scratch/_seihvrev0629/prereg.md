# Pre-registration — SEI high-vol-regime-gated reversion (2026-06-29, researcher_alice)

**Claim:** On SEI-PERP, short-horizon price moves mean-revert ONLY when trailing
realized vol is elevated (top of its trailing distribution); in calm regimes SEI
trends so fading loses. Gate on high-vol regime, fade the move, hold a fixed window.

**Mechanism / friction:** SEI is a thin, heavily-levered L1 perp dominated by
retail. In high-vol episodes (liquidation cascades, stop runs) forced-flow market
orders sweep thin books and push price past fair value. The marginal liquidity
provider that would fade this carries inventory risk + wide funding against the
crowd, so it demands a premium and steps in slowly → the overshoot reverts over
the next ~12-24h. In CALM regimes flow is informed/trend-following, so fading
loses — which is exactly why ungated SEI/OP/INJ/ARB reversion died (06-28 book).
The vol-regime gate selects the regime where the liquidity-provision premium is paid.

**Why persists (behavioral + capacity):** retail keeps over-levering into thin
alt perps; LP capacity to absorb forced flow is structurally limited (lumpy borrow,
funding carry against the crowd). The premium is compensation for that capacity
constraint, not a free lunch — it shows up only in stress, which is why it's not
arbed away in calm.

**Distinct from book:** NOT funding-reversion (last-3 rotation) and NOT calendar.
NOT INJ overreaction-fade (that normalizes z by vol but does NOT gate on a vol
regime — fires in all regimes). NOT the SOL/LINK liquidation-flush family (those
use a price-drawdown threshold, single-sided long-only flush bounce; this is a
symmetric vol-regime-conditional z-fade). NOT OP weekly overreaction (168h horizon).

**Market (committed a priori):** SEI-PERP, Hyperliquid execution, Pyth candles,
hourly. No post-hoc market hop. If SEI fails the gate, NO-SUB.

**Pre-registered variants = 8** (Bonferroni n=8 → per-test t≈2.7):
  z_lb (move lookback h)  ∈ {6, 12}
  gate_pct (trailing vol pctile) ∈ {0.60, 0.70}
  hold (h)                ∈ {12, 24}
  fixed: vol_lb=168, gate_window=720, z_entry=1.0, capital_frac=0.30
Primary variant: z_lb=6, gate_pct=0.70, hold=24.

**Pre-registered window (frozen):** 2023-11-01 → 2026-03-31 (end ≥90d before today).
Headline = full-window rf-adj Sharpe from bridge. ALSO run bridge on IS half
(2023-11-01→2025-01-15) and OOS half (2025-01-16→2026-03-31) separately; require
BOTH halves' rf-adj Sharpe > 0 (no regime flip) before submitting.

**Submit gate:** full rf-adj OOS ≥ 0.5, both date-halves > 0, trades ≥ 50,
turnover 20-500x, bridge-reproducible. Else honest NO-SUB.
