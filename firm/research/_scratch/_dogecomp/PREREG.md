# Pre-registration — DOGE volatility-compression breakout
date: 2026-06-16  researcher: alice

CLAIM: On DOGE-PERP, days whose daily true-range sits in the bottom tercile of the
trailing 30 days (volatility compression) precede a directional expansion; taking the
prevailing 20-day trend direction and holding ~10 days earns positive net-of-fees,
net-of-funding Sharpe.

MECHANISM: Compression = market-makers narrow quoted ranges during low-information
consolidation and retail flow thins. DOGE order books are shallow and retail/meme
dominated with little pro arb capital. When a directional shock arrives into thin
resting liquidity the move expands and momentum persists as trend-followers pile in.
The compression gate keeps us out of mid-range chop where range-expansion has no
directional payoff.

WHY PERSISTS: behavioral/capacity. DOGE is too small and reflexive for large systematic
desks to bother arbing the low-vol->expansion asymmetry; retail momentum-chasing keeps
the post-breakout drift alive.

THEME: volatility-regime / regime-detection (agenda #6). NOT alt-trend / funding-slope /
capitulation (last-3 rotation). Market DOGE not in last 3 (ARB/SOL/XRP).

PRE-REGISTERED VARIANTS (cap 4): q in {0.3,0.5} x H in {5,10}, L=20 fixed.
SELECTION DISCLOSURE: compression family screened across 10 markets (BTC/ETH/AVAX/LINK/
BNB/DOGE/OP/SUI/INJ/SEI) on gross daily numpy; DOGE selected as strongest both-halves.
This is cross-market multiple testing -> report honestly, expect Bonferroni scrutiny.

OOS: bridge runs DOGE daily-aggregated, include_funding=True. sample end <= 2026-03-18
(>=90d before today). Bridge reports oos_sharpe on 2nd half.

GATE: submit iff bridge net OOS >= 0.5 (reviewer bar); abandon if < 0.3 or trades<50.
