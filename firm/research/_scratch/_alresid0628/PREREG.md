# Pre-registration — alice 2026-06-28 — cross-asset beta-residual reversion

Frozen BEFORE computing any stats.

## Claim (one sentence)
On a liquid alt perp, the idiosyncratic return component (alt return minus its
rolling beta to BTC) overshoots on alt-specific flow and mean-reverts over the
next ~1 day, so fading the recent residual earns a positive net-of-fee Sharpe.

## Mechanism
Alt perps decouple from BTC on name-specific flow: a single basis/HFT desk
unwinding inventory, a token-unlock sale, an exchange-listing pump, a liquidation
pocket in a thin alt book. That flow pushes the alt away from where its BTC beta
says it "should" be (residual = r_alt - beta*r_btc). The participant who would
flatten the dislocation is a relative-value / pairs desk that must warehouse the
alt leg against a BTC hedge; alt perp books are thin and the desks are
balance-sheet / funding constrained, so they only step in once the residual is a
couple of sigma out and close it over the following day. Persistence is
capacity + behavioral: the RV desks are few and small relative to retail
momentum flow on alts, so the residual is not arbed to zero intrabar.

## Why persists
Capacity-limited RV arbitrage on thin alt-perp books: the marginal corrector
must hold inventory risk that levered MMs won't, so the edge recurs rather than
being competed away. (capacity / behavioral)

## Pre-registered variants (CAP 10; will report honest tried count)
- Markets: {LINK-PERP, ARB-PERP, XRP-PERP}  (NOT in the existing residual family
  sui/avax/tia; full pyth history; liquid)
- beta lookback = 168h (fixed)
- signal window (recent-residual sum) = 24h (fixed)
- z-scale (clamp denom) tested at {2.0} ; one fallback {1.5} on the chosen market
- gross = 0.90 (fixed), rebalance band = 0.20 (fixed)
=> 3 markets x 1 z = 3, + up to 1 fallback z on the winner = max 4 bridge runs.

## OOS / windows (frozen)
- Bridge prelim run window: 2023-11-01 -> 2026-03-28 (end >= 90d before today
  2026-06-28). oos_sharpe = bridge rf-adjusted full-window Sharpe (this is what
  the reviewer reproduces).
- Self-check date split (NOT for headline, for honesty): IS 2023-11-01->2025-01-15,
  OOS 2025-01-16->2026-03-28. Submit only if BOTH halves net-positive and full
  window oos_sharpe >= 0.3.

## Execution venue
hyperliquid (single execution leg = the alt; BTC is a DATA market only, used to
compute beta). Funding included.

## Kill rules
- 0 trades -> abandon.
- full-window oos_sharpe < 0.3 net -> do not submit.
- IS/OOS sign flip -> do not submit (regime artifact, per prior lessons).
