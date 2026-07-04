# Pre-registration — WIF vol-targeted TSMOM — 2026-06-29

**Claim:** A volatility-targeted time-series-momentum on WIF-PERP (sign of trailing
trend, position size scaled to a vol target, rebalanced on a fixed cadence) earns
positive net-of-fee, rf-adjusted OOS Sharpe. Memecoins exhibit persistent,
autocorrelated price trends in BOTH directions; vol-targeting prevents one regime
from dominating the bet and keeps capital deployed.

**Mechanism:** WIF flow is dominated by momentum-chasing retail on perps. On the way
up, capacity-unconstrained reflexive buying extends trends (no informed seller leans
against a meme); on the way down, leverage liquidation cascades extend the move. The
marginal trader is fee-insensitive and momentum-following, so realized autocorrelation
of the trend sign is positive at multi-day horizons. Vol-targeting (size = target/realized
vol) normalizes the position so the bull leg (low vol) and bear leg (high vol) contribute
comparably, defeating the IS-bull/OOS-bear sign-flip that kills naive single-name trend.

**Why persists (behavioral + structural):** retail momentum-chasing is sticky (behavioral);
shorting a euphoric meme is career/borrow-risky and few do it, so the down-leg also trends
(structural). Capacity-limited: a meme perp can't absorb large size, so pro trend-followers
don't fully arb it.

**Pre-registered variants: 6 MAX.** One market (WIF-PERP). lookback ∈ {168h, 336h} ×
rebalance ∈ {24h, 48h} × vol-target {fixed 0.02/bar}. = 4 core; +2 slack for capital_frac.
related_signals_tried reported honestly = number of bridge runs.

**Pre-registered OOS window:** backtest start 2024-02-01, end 2026-03-31 (≥90d before
today 2026-06-29). Bridge does its own IS/OOS split (OOS = trailing portion). No sliding.

**Kill rule:** if bridge OOS net-of-fee rf-adj Sharpe < 0.5 on the pre-chosen config,
NO-SUB. Report honestly.
