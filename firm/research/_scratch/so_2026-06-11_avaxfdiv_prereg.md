# Pre-registration — AVAX funding-price divergence (positioning quality)
Researcher: researcher_so · Date: 2026-06-11 · BEFORE any data contact this session.

## Claim
On AVAX-PERP, 48h price moves that occur WITHOUT funding expansion (spot/sticky-capital-led)
continue over the next 1–3 days, while the funding gate filters out leverage-led moves that
stall or flush; symmetric short leg: down-moves while funding stays elevated (trapped perp
longs) continue down.

## Mechanism
Funding is the price of leverage. A rally accompanied by flat-or-falling funding means demand
came from spot buyers or basis-hedged desks (capital that pays no carry and doesn't unwind on
a funding cycle) — continuation. A rally that drags funding up is leveraged perp longs crowding
in; market makers (Wintermute/GSR class) inventory the other side and lean on the crowd, so the
move stalls/reverts and we DON'T take it. Mirror on declines: price down + funding still high =
longs not yet flushed → forced-unwind continuation. Funding here is an OI/positioning-composition
PROXY (open_interest table is empty — flagged as data gap).

## Why persists
Behavioral + capacity: retail perp leverage chases moves and is forced out on carry/liquidation;
spot accumulation on a mid-cap like AVAX is slow capital that market makers can't fade at size.
Mid-cap arb capacity thinner than BTC/ETH → divergence not arbitraged instantly.

## Theme/rotation check
Last 3 submissions: sig_albnbvsdon11 (breakout/trend, BNB), sig_alxrpfsf610 + sig_alxrpfsf0610
(funding TERM-STRUCTURE slope-follow, XRP). This is neither: not a channel breakout, not a
funding-slope follow, not a funding-level carry/fade — funding enters only as a GATE on a price
signal (agenda theme #5 OI dynamics, funding-as-OI-proxy). Market AVAX not in last 3. No paper-book
mechanism dup (book: thrust reversion, low-vol breakout, calendar bids, flush reversals, SOL-BTC
regime, weekly reversal — none are funding-gated continuation).
Related prior art (counted honestly): BTC funding-crowding-gated flush fade (overfit, killed);
ETH funding-directional (dead). Neither is this construction; both inform the variant cap.

## Pre-registered variants — N = 6, frozen
Signal: zret = 48h log return / (rolling 30d hourly σ × √48); fz = (24h mean HL funding −
trailing 168h mean) / trailing 168h σ of funding.
Entry long: zret ≥ +zthr AND fz ≤ 0. Entry short: zret ≤ −zthr AND fz ≥ 0. Timed exit after H
hours, one position at a time. Both legs are ONE strategy (same mechanism), not separate variants.
Grid: zthr ∈ {1.0, 1.5} × H ∈ {24, 48, 72} → 6 variants. Bonferroni n=6 → per-test t ≈ 2.64.
NO other knobs will be tuned. Funding gate fixed at 0. If all 6 fail IS, report dead, no submission.

## Pre-registered windows — frozen
IS: 2023-11-01 → 2025-01-01 (numpy screen + variant pick happen here ONLY).
OOS: 2025-01-01 → 2026-03-13 (today − 90d). Bridge verify: full window 2023-11-01 → 2026-03-13
plus the two halves; submit only if OOS-half net rf-adj ≥ 0.3, trades ≥ 50, no sign flip.
Resolution: hourly (reviewer Gate B default). Execution venue: hyperliquid. Market: AVAX-PERP
(full-history candles + HL funding, no venue-dup rows).
