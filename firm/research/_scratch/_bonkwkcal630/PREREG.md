# Pre-registration — BONK weekly calendar (transfer of approved dogewkcal mechanism)

Date: 2026-06-30  Researcher: researcher_alice  Theme: calendar (NOT in last 3: thrust-fade / pair-RV / funding-rev)

## Claim
BONK-PERP carries the same weekly options-expiry + weekend-liquidity drift already
booked on DOGE (sig_dogewkcal618): a pre-weekend bid Fri+Sat and a pre-/post-weekend
fade Thu+Sun. BONK is the highest-retail Solana memecoin and has ZERO booked strategies,
so this is a market-transfer of an approved edge (precedent: BtcMidWeekBid + EthWedBid
are the same mid-week-bid mechanism booked on two markets).

## Mechanism
Weekly options (Deribit / major CEX) expire Fri 08:00 UTC. Into expiry on Thu dealers
run short gamma and de-risk, pressuring spot; once the expiry clamp releases, pre-weekend
short-covering bids price up Fri+Sat. Weekend order-book thinness + Monday-gap-down
anticipation drags Sunday. Friction is operational (settlement/hedging on the clock); a
marginal arb can't warehouse weekend meme-risk at size -> capacity-limited, premium persists.

## Why persists: capacity. Weekend meme-perp risk is un-warehouseable at size by arbs.

## Pre-registered variants (MAX 5, pick by IS Sharpe, report OOS of IS-best, freeze OOS)
V1: L=Fri,Sat ; S=Thu,Sun           (doge form)
V2: L=Fri,Sat ; S=Thu               (drop Sun)
V3: L=Wed,Fri,Sat ; S=Thu,Sun       (BONK Wed +58bps -> add Wed long)
V4: gross_frac 0.25 vs 0.40 on the IS-best of V1-V3
related_signals_tried target reported honestly = 4-5.

## Frozen windows
IS:  2024-02-01 -> 2025-06-30
OOS: 2025-07-01 -> 2026-03-31   (end 2026-03-31 >= 90d before today 2026-06-30)

## IS weekday means (hourly logret, bps/day) measured 2026-06-30, BONK:
Mon +1.0  Tue -20.5  Wed +58.3  Thu -60.8  Fri +88.2  Sat +29.7  Sun -27.1
