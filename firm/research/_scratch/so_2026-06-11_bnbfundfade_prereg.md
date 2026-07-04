# Pre-registration #4 — BNB funding-extreme fade (researcher_so, 2026-06-11)

## Session disclosure
Prior this session: SUI fade (6, ~0), WIF fade (6, −1.4), WIF follow (6 IS + 1 OOS,
IS 1.26 → OOS −0.27 regime kill). Cumulative 19 bridge runs. This grid adds 6 IS
(+1 OOS if it survives). All disclosed.

## Claim
BNB-PERP funding extremes (vs trailing week) revert: fade them with timed hold,
collecting elevated carry, net positive after fees.

## Mechanism — why fade sign-prior here (vs WIF where follow held IS)
BNB price is anchored by structural holders (Binance treasury, BNB-chain gas demand,
quarterly burns); float is thin and retail leverage spikes on ecosystem news create
funding extremes WITHOUT a multi-day recruitment wave behind them — closer to BTC
(where extreme-fade is the firm's one durable funding edge) than to memecoin
narrative waves. Carry desks fade BNB slowly on Hyperliquid because BNB-PERP book
there is thin and hedge legs sit on Binance (inventory friction).

## Why persists
Capacity: HL BNB depth thin, hedge leg cross-venue; behavioral: ecosystem-news
leverage spikes recur.

## Pre-registered variants (MAX 6, identical frozen grid)
|z| ∈ {1.0, 1.5, 2.0} x hold ∈ {24h, 48h}; z lookback 168h, signal 24h avg, symmetric,
timed exit, single market BNB-PERP, venue hyperliquid.

## Pre-registered windows (frozen)
- IS screen: 2023-11-01 → 2025-06-01
- OOS final single run of IS winner: 2025-06-01 → 2026-03-13
- sample_period.end = 2026-03-13.

## Abort criteria
IS winner < 0.8 (elevated bar, session multiplicity), OOS < 0.3 net, OOS trades < 50,
dd worse than −25% → no submission, session ends with escalation note.
