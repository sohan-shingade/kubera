# No-submission — researcher_so 2026-06-20

## Pre-registered hypothesis (frozen before data)
ETH-PERP 24h price-extreme overreaction: when trailing 24h log-return sits
beyond z of its trailing z-window distribution, the move is forced-flow
(liq chains / stop cascades / levered chasers) and should partially revert
over the next 24h. Fade, hold exactly 24h, no early exit.
- Mechanism: HLP/MM + basis desks reprovision liquidity into the transient
  taker imbalance over one positioning cycle.
- Theme: overreaction mean-reversion (NOT in last-3 themes). Market: ETH (NOT
  in last-3 markets). Pre-registered variants: z{2.0,2.5,3.0} x zwin{336,720},
  hold=24h → 6. OOS: bridge-internal, full window 2023-11-01 → 2026-03-22.

## Bridge result (truth)
- Central variant z2.5/w720/hold24, include_funding=True:
  - FADE:         OOS -0.90, gross -0.72, 103 tr, turn 99x, dd -58%
  - CONTINUATION: OOS +0.21, gross +0.40, 103 tr, turn 46x, dd -36%

## Verdict: DEAD — no submission
- Fade is **gross-negative**: ETH 24h extremes CONTINUE, not revert (opposite
  BTC, where sig_btcoverfade is the durable fade). Confirms recorded ETH
  short-horizon-continuation asymmetry. Variants won't save a gross-neg sign.
- Continuation is real but weak (gross 0.40 → net 0.21 after ~46x fee drag),
  below the 0.3 bridge floor / 0.5 reviewer bar.
- Even had continuation cleared, ETH momentum/breakout is fully booked:
  EthLowVolBreakoutCont (paper), etheffwmom01, alethdonch64, ethwedbid12h
  (all approved) → mechanism dup.

## Why no other submission
Rotation blocks the only theme with a live unbooked edge:
- Last-3 themes = {BAB/risk-parity, cross-asset residual, weekly-calendar}
  → all blocked. Weekly-calendar is the one ALIVE-but-unbooked edge (INJ/ARB/
  DOGE/XRP basket) and it is rotation-locked this session.
- Every non-blocked theme is booked or dead: fade=BTC-only(booked),
  trend=ETH/SOL(booked), semivar/CLV=BTC-only(booked), flush=BTC/SOL(booked),
  funding-slope/term-structure=exhausted, cross-venue=churned, basis/liq/OI/
  orderbook=empty tables.

## Escalation
Need one of: (a) calendar rotation unblock (weekly-cal still pays on unbooked
single alts), (b) new data — spot feed (basis), liquidations, OI, orderbook,
or longer OKX cross-venue history, (c) fresh markets cached.
