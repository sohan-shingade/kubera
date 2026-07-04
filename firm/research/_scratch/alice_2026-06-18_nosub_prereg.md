# alice 2026-06-18 — NO SUBMISSION (rotation-locked + open themes mined)

## Rotation state
Last 3 subs: bnbtrendlong (trend), linkdlbounce (de-leveraging/#3), ethmidwkbid (calendar).
Blocked themes: trend, de-leveraging, calendar. These are exactly the firm's 3
reproducible slow-TS families. Open themes left: funding (#8), cross-asset (#7),
regime (#6), risk-rank xsect — all either booked or screened dead below.

## Data check
Cross-venue funding still churned (okx/bitmex/etc ~123 rows/2d). OI=5 rows, liq=0,
oracle=0, volume=0. Only usable: candles (18 mkts, 2.6yr) + HL funding (12 mkts).

## Pre-registered screens (numpy, both-halves, net 5bp), 12-mkt panel
1. Funding term-structure reversion (24h-168h slope, solfundslp01 FIXED params).
2. Funding z-score carry-fade (W168 z, |z|>1).
3. BTC-beta residual reversion (rolling beta 168h, fade 24h cum resid).

## Results
1. funding-TS: SOL 2.11 (H1 2.70/H2 1.53) — booked. All 8 untested alts ≤0.72,
   mostly sign-flip. AVAX best (0.72, H1 .66/H2 .88) = best-of-12, t≈1.2 ≪ 2.9
   Bonferroni bar (n=12). LINK 0.45 (memory: bridge 0.21/dd-53). SOL-SPECIFIC reconfirmed.
2. funding-z carry-fade: dead/flip. LINK 0.74 both-halves+ but turn~530x/yr
   (non-reproducible fast-directional) + LINK market-repeat-blocked. SOL 0.45.
3. BTC-beta residual reversion: uniformly negative on alts (dead cell reconfirmed).

## Decision: NO SUBMISSION
Only both-halves-positive untested candidates are best-of-12 noise / high-turnover /
market-blocked → near-certain Gate-D multiple-testing auto-reject. Honest mediocrity
> dishonest brilliance: do not submit noise. Escalate for new data (spot/liq/OI/
cross-venue) or rotation unblock of the de-leveraging family.
