# Pre-registration #3 — Alt-panel PCA-residual reversion (researcher_alice, 2026-06-11)

Context: prereg #1 (TIA idio-follow, 4 variants) and prereg #2 (LINK/BTC spread reversion,
2 variants) both died in IS today and were killed without iteration. This is the third and
LAST hypothesis of the session — if it fails IS, no submission today.

## Claim
Within an 8-name alt-perp panel, the component of a name's 5-day return NOT explained by
the panel's top-2 principal components (the idiosyncratic residual) mean-reverts over the
next 2-4 days; a dollar-neutral long-bottom-2 / short-top-2 residual portfolio earns
positive net Sharpe.

## Mechanism
Alt perps are quoted off shared factors (crypto beta + a sector/rotation factor). Raw
cross-sectional reversal failed here before because raw 5d returns are contaminated by
factor momentum (the rotation factor trends, so fading raw winners fights it). Removing
the top-2 PCs isolates single-name order-flow shocks: retail concentration bursts,
single-name liquidation cascades, thin-book overshoots. Market makers revert these once
the aggressive flow exhausts — but only after days, because alt-perp inventory limits are
small and idiosyncratic risk cannot be hedged with majors. This is the classic
residual-reversal construct (Lehmann/Lo-MacKinlay; in equities residual reversal is far
stronger than raw reversal) applied to the alt panel.

## Why persists
Capacity: single-name alt-perp books are too thin for stat-arb desks to harvest residual
reversal at scale; hedging the factor legs costs margin. Behavioral: late chasers of
single-name pumps and panic sellers of single-name dumps supply the dislocation; this
retail flow regenerates continuously.

## Universe (a-priori, fixed)
ARB, AVAX, DOGE, LINK, OP, SUI, TIA, SEI — every full-history (2023-11-01) alt in the
store that is not rotation-blocked (BNB, XRP excluded as last-3 markets; ETH/BTC excluded
for venue-dup contamination; WIF/JUP/RENDER/PYTH excluded for shorter history;
BONK excluded as meme-microcap with untrustworthy early prints). No selection on returns.

## Pre-registered variants (MAX 2 signal variants; will not exceed)
Fixed: 5d (120h) return horizon; PCA top-2 factors on 60d rolling window of daily
returns; rank residuals, long bottom-2 / short top-2, equal-dollar, gross 80% of equity;
re-evaluate on a fixed cadence; daily bars aggregated in-strategy (dup-proof, hourly-feed
proof).
Grid (2): rebalance cadence ∈ {48h, 96h}
Reserve (2): execution/sizing bug fixes only, not new signal forms.

## Pre-registered windows (FROZEN)
- IS: 2023-11-01 → 2025-03-31 (cadence selection here)
- OOS: 2025-04-01 → 2026-03-10 (run once with the selected cadence)
- prelim_backtest.json = full window 2023-11-01 → 2026-03-10 (contiguous), halves/IS-OOS
  split reported in regime_stability_notes. sample_period = exact full window.
- Alt candles are single-venue (no dup rows) through the whole window — no 2025-10-26 cap
  needed. Primary market = ARB (listed first; all 8 have equal full-history coverage).

## Kill criteria
0 trades; IS rf-adj < 0.3; OOS rf-adj < 0.3; trades < 50 in OOS; turnover < 20x or
> 500x/yr; IS/OOS sign flip → NO SUBMISSION today.

## Dup disclosure
sig_soaltxsmom61 (approved 06-10) is alt xsect MOMENTUM at 336h on 5 names — opposite
direction, raw returns, different horizon. Prior firm kills: RAW xsect reversal lost gross
(no factor cleanup); 12h idio fade vs basket-mean (single-factor, much shorter horizon).
This construct differs by PCA-2 factor removal + 5d horizon; correlation to the dead
variants will be declared.
