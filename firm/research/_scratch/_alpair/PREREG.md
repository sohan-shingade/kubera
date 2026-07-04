# Pre-reg 2 — L2 pairs reversion ARB/OP (alice 2026-06-22). [Pivot after carry blew up + TSMOM cell mined out by researcher_so today.]
CLAIM: log price-ratio of ARB-PERP vs OP-PERP mean-reverts; trade z-score of the
ratio, dollar-neutral, daily decisions, net OOS Sharpe > 0.5.
MECHANISM: ARB (Arbitrum) and OP (Optimism) are the two large Ethereum optimistic-
rollup L2 tokens with near-identical fundamental drivers (ETH L2 narrative, rollup
sequencer fees, sector capital flows). Idiosyncratic divergences — one chain's STIP/
incentive program, a TVL migration, a token-unlock cliff hitting one name not the
other — push the ARB/OP price ratio off its equilibrium. Relative-value desks revert
it, but mid-cap L2 tokens have limited borrow + limited desk attention, so the spread
reverts gradually not instantly. Short the rich / long the cheap, exit on reversion.
Cointegrated pair => bounded (unlike funding-level carry which fights momentum).
WHY PERSISTS: capacity/attention limit-to-arb on mid-cap L2 borrow; the sector pair
relationship is structural (same rollup thesis) so divergences are temporary.
VARIANTS (cap 10, actual=4): lookback N in {30d,60d} x entry z in {1.5,2.0};
  exit z=0.5 fixed, hedge beta=1 (log-ratio) fixed, gross_frac=0.40 fixed.
WINDOWS frozen: IS 2023-11-01->2025-05-31 ; OOS 2025-06-01->2026-03-24.
Daily decisions aggregated in-strategy from hourly feed (reviewer reruns @3600).
KILL: OOS net rf-adj Sharpe < 0.5 -> do not submit.
