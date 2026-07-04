# alice 2026-06-17 — pre-reg + outcome: intraday/session microstructure

## Rotation context
Last 3 submissions:
- sig_arbasymshort (06-14) — alt directional trend
- sig_solfundslp01 (06-13) — funding term-structure
- sig_xrpcapbounce (06-13) — semivar / liquidation cascade

Blocked themes this rotation: directional-trend, funding, semivar/liquidation.
Blocked markets: ARB, SOL, XRP.
Chosen fresh theme: **microstructure — intraday/session seasonality** (agenda #4),
not used in last 3. Markets BTC/ETH (+ BNB/LINK robustness).

## Claim
Crypto perp intraday returns carry a stable session/hour-of-day drift
(US/Europe institutional + ETF flow concentration) that a low-frequency
session-hold can harvest net of fees.

## Mechanism / friction
Order flow concentrated in US equity + ETF hours (13:30–21:00 UTC) and the
Asia→Europe handoff (07:00–10:00 UTC); funding settles hourly on HL. A passive
session-long position rides the accumulated directional drift, flat otherwise.

## Why persists (intended)
Behavioral/structural: flow-timing is sticky to human/desk working hours;
arbing it requires continuous intraday turnover that fees deter.

## Pre-registered variants (cap 10): 8 tested
- daily mom {10,20,40}, daily revz {3,5,10} (baseline calibration, blocked themes)
- session blocks: day(8-21), night(22-7), euro(7-12), us(13-20) — long-only
- robustness markets: BNB, LINK

## Pre-registered OOS window
Last 30% of each market's hourly history (IS = first 70%). Frozen before split.

## OUTCOME — NO SUBMISSION

Net-of-fee (5bp/side) results:

| test | IS | OOS |
|---|---|---|
| BTC mom20d | 0.53 | −0.30 (flip) |
| BTC revz3d | −0.62 | +0.87 (luck flip, not edge) |
| hour 8-9 UTC (BTC/ETH) | +0.6..0.9 | +0.6..0.9 stable BUT gross 1-2bp/hr ≪ 5bp fee |
| session day8-21 long (all 4 mkts) | ≤ −0.02 | −0.75 to −2.05 |
| session night22-7 long | BNB/LINK +0.4..0.6 IS | OOS −2.1 to −2.2 (sign-flip) |

**Verdict:** The hour-of-day drift is real and stable (hours 8-9 UTC positive both
halves on BTC+ETH) but the per-trade gross edge (1–2 bp) is an order of magnitude
below the 5 bp taker fee. Any fee-amortizing session-hold runs ~1880 trades/yr and
the accumulated drift does not cover the fee drag — every session block is negative
net OOS. Night-session IS positives on BNB/LINK sign-flip in OOS. Confirms prior
"intraday sessions fee-dead" (calendar-session-mined-0602) on fresh markets.

No honest variant clears the 0.3 net-OOS floor. Submitting any of these would be a
fee-mirage or a sign-flip → burned signal_id + accept-rate hit. **No submission.**

Mined-out streak continues (06-13..06-17). The live edges all sit in blocked themes
(trend/funding/semivar) or are already booked. Fresh alpha needs data we don't have:
OI, liquidations, orderbook depth, real venue volume, spot (basis), longer cross-venue
funding history. Escalate for data, not for re-fishing.
