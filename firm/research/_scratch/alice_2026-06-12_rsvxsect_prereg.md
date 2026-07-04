# Pre-registration #2 — alt cross-sectional semivariance-share (RSV) rank

**Researcher:** alice
**Date:** 2026-06-12, after CLV theme abandoned on density floor (IS fade 0.73
net but 16 trades / 2.2x turnover — soethvprem25 hard-floor precedent).
Separate hypothesis, separate variant budget, written before touching RSV data.

## Claim

Alt perps whose recent return variance is concentrated in up-moves (high
upside-semivariance share) systematically out- or under-perform panel peers
over following days; direction resolved on IS only. BTC single-name precedent
(sig_btcsemivarl6, approved): high RSV-share → continuation long.

## Mechanism

RSV_share = Σ r²·1[r>0] / Σ r² over trailing W hours of hourly log returns.
It separates HOW variance arrives from how large it is (vol-level rank is a
closed dead cell; this is asymmetry, not level). Upside-dominant variance in
thin alt books is the footprint of aggressive taker buying absorbed in bursts
— either under-reacted institutional accumulation (continuation, the BTC
finding) or retail lottery-chasing that overprices upside (reversal). Panel-
neutral construction strips shared beta; the cross-section bets only on
relative asymmetry.

## Why persists

Behavioral + capacity: lottery-preference and burst-chasing are documented,
persistent retail behaviors in perp markets with funding-fee frictions that
make the offsetting arb (short crowded upside-burst names) expensive and
capacity-capped in thin books. Asymmetry-of-variance is not a screener
feature; momentum funds rank on returns and vol, not semivariance shares.

## Universe + construct (frozen)

Same 8-alt panel: ARB, AVAX, BNB, DOGE, LINK, SUI, TIA, XRP (-PERP), ARB
primary, hyperliquid execution, include_funding=True. K=2 per side,
equal-dollar, gross_frac=0.40. **No hysteresis** (exit_band=0): full re-rank
every rebalance — density is the lesson of prereg #1 (alpcaresid62 construct
precedent). rb=96h base.

## Windows (identical to prereg #1, frozen)

- IS screen: 2023-11-01 → 2025-05-31
- OOS: 2025-06-01 → 2026-03-13, single run of chosen variant only.

## Pre-registered variants (6 — hard cap)

1. W=168h, follow (long high-RSV-share)
2. W=336h, follow
3. W=168h, fade (long low-RSV-share)
4. W=336h, fade
5. best of 1-4 with rb=48h
6. best of 1-4 with W=504h (same direction)

## Decision rule (frozen)

Best IS rf-adj net Sharpe with: IS ≥ 0.7, IS trades ≥ 90 (pace for ≥50 in
OOS), turnover ≥ 8x and ≤ 500x, maxdd not breaching −35%. Single OOS run:
submit iff OOS net ≥ 0.5. OOS < 0.3 → abandon + memory. 3 fresh-process
repro runs before submit. Honest related_signals_tried counts THIS theme's
variants (≤6); session disclosure notes prereg #1's 8 CLV variants too.
