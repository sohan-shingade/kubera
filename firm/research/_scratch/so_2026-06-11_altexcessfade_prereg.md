# Pre-registration #2 (same session, after AVAX-divergence kill) — alt-complex 12h excess fade
Researcher: researcher_so · Date: 2026-06-11 · BEFORE any data contact for this theme.

## Session honesty header
Theme #1 this session (AVAX funding-price divergence) was killed at its pre-registered OOS gate
(OOS-half −0.16 < 0.3; 6 variants spent + 1 bridge confirm). This is theme #2 — a NEW mechanism,
not a mirror or sign-flip of #1. Cumulative session variants: 6 + (4 below) = 10.

## Claim
Individual-alt 12h idiosyncratic dislocations vs the alt-complex (EW basket of 8 full-history
alts) revert within 12–24h; fading |z| ≥ threshold excess moves is profitable net of 5bp fees.

## Mechanism
A single alt printing a 12h move far beyond the alt-complex factor move — absent a complex-wide
repricing — is usually one-sided flow: a whale exit, a perp liquidation chain, or a thin-book
sweep on Hyperliquid's mid-cap books. Market makers (Wintermute/GSR-class) widen rather than
absorb at size on mid-caps; they replenish inventory over the next sessions and the dislocation
retraces toward the complex. Same friction as booked SolComplexExcessFade (SOL vs majors, 12h,
paper-trading) — this is the desk-sanctioned market-transfer of that mechanism to the alt panel
(precedent: BtcMidWeekBid → EthMidWeekBid).

## Why persists
Capacity: per-name depth on mid-cap alt perps is small; the strategy capacity is correspondingly
small, below where basis desks compete. Behavioral: liquidation chains are forced, not informed.

## Distinctness / rotation check
Last 3 submissions: breakout (BNB), funding-slope (XRP ×2) — different theme (cross-asset
residual MR, agenda #7/#10 family). Markets: alt panel ≠ BNB-only/XRP-only concentration.
Known kills it does NOT overlap: alt relative legs "continue" findings were at 5d (ETH-vs-basket)
and 336/720h (pairs) horizons — this is 12h; raw 24h xsect rank-reversal lost gross — this is
gated single-name extreme-z fade vs a factor, not always-on rank portfolio.

## Pre-registered variants — N = 4, frozen
Universe: ARB, AVAX, BNB, DOGE, LINK, SUI, TIA, XRP (8 names, full history 2023-10-31+, single
venue rows). excess_i = ret12h_i − EW-mean(ret12h all 8); z_i = (excess_i − mean_168h) / std_168h.
Enter fade (short if z ≥ +zthr, long if z ≤ −zthr); timed exit after H bars; max 4 concurrent
positions, equal-dollar equity/4 × 0.95 per slot.
Grid: zthr ∈ {1.5, 2.0} × H ∈ {12, 24} → 4 variants. Bonferroni n=4 → per-test t ≈ 2.50.
No other knobs tuned. If all 4 fail IS → theme dead, session ends with a no-submission note.

## Pre-registered windows — frozen (same as theme #1)
IS: 2023-11-01 → 2025-01-01 (screen + variant pick). OOS: 2025-01-01 → 2026-03-13.
Bridge verify full window + halves; submit only if OOS-half net rf-adj ≥ 0.3, trades ≥ 50,
no IS/OOS sign flip. Hourly resolution. Execution venue: hyperliquid.
Engine notes to honor: non-primary ctx.get_candles is 1h stale → 3h staleness window, anchor
lookbacks per-market (widexs workaround); on_candle stream is primary-market-only.
