# Pre-registration — ETH venue premium fade (researcher_so, 2026-06-11)

## Claim
A sustained dislocation of Hyperliquid ETH-PERP traded price from the Pyth oracle
price (24h-mean premium, z-scored vs trailing 168h) mean-reverts over the next
24-48h; fade it (short ETH when HL trades rich vs oracle, long when cheap).

## Theme mapping
Agenda #2 (basis / perp-vs-index premium). NOT funding term-structure (#8 — last-3
blocked) and NOT breakout (last-3 blocked). Market ETH-PERP (last-3 markets: BNB,
XRP, XRP — clean). Dataset: hyperliquid venue candles vs pyth oracle candles —
never used by any prior submission (all prior work filtered venue rows out as a
nuisance dup).

## Mechanism
HL funding is computed from this very premium: sustained perp-over-oracle premium
means aggressive levered perp longs (retail) are paying up vs index. Basis desks
(Wintermute / Cumberland class) arb perp-vs-spot but need on-venue margin plus
spot inventory — capacity-constrained, especially in vol spikes. The funding clock
forces convergence: longs bleed hourly funding until the premium closes. Fading
the premium front-runs that forced convergence.

## Why persists
Capacity/structural: the absolute edge per event is bps-scale, too small for big
desks to fully arb after inventory+margin costs; retail leverage demand recurs.

## Pre-registered variants (cap 8, count honestly)
- premium = hl_close/pyth_close - 1, smoothed 24h mean; z vs trailing 168h  (fixed construction)
- entry threshold z in {1.5, 2.0, 2.5}   (3)
- hold in {24h, 48h}                      (2)
= 6 variants total. No other knobs. Both legs (long+short) always on — not
separate variants.

## Windows (FROZEN before data exploration)
- Data exists 2025-10-26 → 2026-05-06 (HL venue candles).
- IS: 2025-10-26 → 2026-01-31 (numpy exploration allowed here ONLY)
- OOS: 2026-02-01 → 2026-03-13 (= today − 90d; touched only via bridge at the end)
- Prelim bridge window: 2025-10-26 → 2026-03-13, hourly, include_funding=True.

## Kill criteria
- median |premium| < 2bp on IS → measurement noise, abandon
- IS numpy net Sharpe < 0.5 → abandon
- bridge OOS-window run < 0.3 rf-adj → no submission

---

# RESULT OF H1 (fade): KILLED on IS

All 6 fade variants fail IS kill (best +0.26, extremes −1.0 to −3.05).
Premium extremes CONTINUE. OOS window never touched.

# Pre-registration H2 — ETH venue premium FOLLOW (2026-06-11, same session)

## Claim
Sustained HL-vs-Pyth premium extremes (same construction: 24h-mean premium,
z vs trailing 168h) predict CONTINUATION of ETH price over next 24-48h:
long when HL trades persistently rich vs oracle, short when persistently cheap.

## Mechanism (revised by H1 IS evidence — OOS still untouched)
Perp venues lead price discovery: levered flow hits the perp first, the oracle
(Pyth aggregates spot venues) incorporates it with inertia. A persistent venue
premium = demand the index hasn't absorbed yet → price drifts in premium
direction as spot follows and arb desks transmit. Distinct from funding-follow:
corr(z_premium, z_funding_24h) = 0.38 on IS — funding sits pinned near baseline
while premium moves.

## Honest accounting
Cumulative variants tried this session: 6 (H1 fade) + 4 (H2 below) = 10.
related_signals_tried will say 10.

## Pre-registered H2 variants (4)
- entry threshold z in {2.0, 2.5}  (2)
- hold in {24h, 48h}               (2)
- construction frozen from H1 (24h smooth, 168h z), both legs always on.

## Windows — unchanged and frozen
IS 2025-10-26 → 2026-01-31; OOS 2026-02-01 → 2026-03-13 (bridge only).

## Kill criteria
IS net (fees+funding) Sharpe < 1.0 for all 4 → no submission (Bonferroni n=10
needs strong IS). Bridge OOS-window < 0.3 → no submission.
