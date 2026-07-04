# Pre-registration — ETH high-vol short-horizon reversion (2026-06-26)

THEME: reversion (NOT trend/cross-asset/calendar — clears 3-submission rotation).
MARKET: ETH-PERP @ hourly, hyperliquid execution. (BTC/ETH/SOL not in last-3 markets:
last-3 = meme basket, alt basket, SUI.)

CLAIM: In HIGH realized-vol regimes, ETH hourly returns overshoot and mean-revert
over the next 6-12h; in calm regimes ETH trends, so the fade must be regime-gated OFF.

MECHANISM: high-vol regimes are driven by leveraged liquidation cascades on perps.
Forced sellers/buyers (margin calls) push price past fair value within the hour;
market-makers widen spreads then reload, and the displaced flow reverts once the
cascade exhausts. Participants: leveraged perp longs/shorts, liquidation engines,
MMs. Friction: forced deleveraging + MM inventory risk. Calm regimes lack the
forced-flow overshoot, so symmetric fading there just pays fees against drift.

WHY PERSISTS: behavioral/structural — leverage limits and liquidation mechanics are
fixed exchange parameters; the displaced-flow overshoot recurs every vol spike and
cannot be arbed away without taking the same liquidation-tail risk (capacity-limited).

PRE-REGISTERED VARIANTS: 6 total. z_entry in {1.5, 2.0, 2.5} x hold in {6h, 12h}.
FIXED (not swept): z lookback = 24h; vol-regime gate = trailing-720h realized vol
above its trailing-720h 60th percentile (trailing only, no look-ahead); exit on
hold-expiry OR z crossing back through 0. Long when z<<0, short when z>>0.

PRE-REGISTERED OOS SPLIT (frozen): full bridge window 2023-11-01 -> 2026-03-15.
IS = 2023-11-01 -> 2025-07-01 ; OOS = 2025-07-01 -> 2026-03-15.
end=2026-03-15 is >90d before today (2026-06-26).

ABANDON IF: bridge full-window rf-adj Sharpe < 0.3, OR OOS-half net Sharpe < 0.3,
OR IS/OOS sign-flip (regime mirage), OR trades < 50 OOS, OR deployment < 20%.
