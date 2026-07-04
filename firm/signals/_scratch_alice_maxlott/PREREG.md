# Pre-registration — alice 2026-06-22

## Theme rotation check
Last 3 submissions: xrptueshort (calendar/XRP), linkflush (reversion/LINK), tiaresid
(cross-asset residual/TIA). Recent queue is dominated by single-market vol-target
TSMOM (ARB/BNB/RENDER/AVAX/SEI/DOGE/BONK). The RENDER submission today already
exhausted the {JUP,PYTH,RENDER} fresh-trend scan (PYTH weak, JUP regime-flips).
=> Avoid: calendar, reversion, residual, single-market trend, funding-carry.
=> Pick: a CROSS-SECTIONAL risk-anomaly dimension NOT yet in the book.
Booked xsect dims: beta (BAB, sig_soaltbab0612), vol-level (low-vol, sig_allowvolk4h2),
PCA-residual, residual-momentum. UNBOOKED dimension chosen: the LOTTERY / MAX effect.

## Claim
On the 16-name alt-perp panel, ranking names by trailing "lottery-ness" (the mean of
the top-N daily log-returns over a trailing window) and going dollar-neutral
long the LOWEST-lottery names / short the HIGHEST-lottery names earns a positive
rf-adjusted return, market-neutral, weekly-rebalanced.

## Mechanism (Bali, Cakici, Whitelaw 2011 — the MAX effect)
Retail and degen perp flow over-pays for right-tail / "moonshot" exposure: names with
a recent extreme up-day (a fresh 10x candle, an airdrop pop, a meme thrust) attract
lottery-preference buyers who chase the next outsized move. That demand bids the
high-MAX names above fair value, so they subsequently UNDER-perform. The arbitrageur
who would fade it must SHORT a thin, just-pumped lottery token: borrow is scarce and
punitively priced exactly when the name is hot, and perp short funding is wide, so the
overpricing is not cheaply arbed away. The marginal participant setting the level in
high-MAX names is lottery-seeking retail, NOT basis desks.

## Why persists
Behavioral + limits-to-arbitrage: lottery preference is a sticky retail trait (it does
not learn away), and the names where it bites hardest are precisely the ones that are
costly/risky to short (thin float, hot borrow, wide funding), so the premium survives
rather than being competed to zero. Structural, not a transient mispricing.

## Pre-registered variants (CAP 4 — Bonferroni respected)
Measure = mean of top-`maxk` daily log-returns over trailing `window` days.
Grid: window in {30, 60} x maxk in {1, 3}.  n_legs=3, rebalance=168h, gross_frac=0.40 FIXED.
Direction FROZEN: long bottom-K (lowest MAX), short top-K (highest MAX). Will NOT test
the reverse sign (that would be sign-snooping).
tried = 4. Select the single best cell by FULL-WINDOW net rf-adj Sharpe, REQUIRING both
time-halves positive. If no cell clears net 0.5 with both halves positive => DO NOT SUBMIT.

## Pre-registered OOS window (FROZEN before touching data)
Full window 2023-11-01 -> 2026-03-13 (>=90d before today=2026-06-22). Bridge returns a
single full-window rf-adj number; report H1 (2023-11-01->2025-01-15) as in_sample and
the full-window figure as the headline, with both-halves disclosure (mirrors the
approved BAB/RENDER reporting convention).
