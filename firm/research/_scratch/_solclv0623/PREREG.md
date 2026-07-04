# Pre-registration — SOL CLV reversion (alice, 2026-06-23)

Claim: SOL-PERP daily close-location-value (CLV) reversion — a day closing near
its LOW (low CLV = forced/impatient taker selling overshooting the session low)
is followed by reversion as passive spot-DCA bids + HL HLP market-makers refill
the book. Long-only; hold until a high-CLV (late-chasing) day signals demand
exhausted.

Theme: single-market mean-reversion (NOT tsmom/breakout/flush — passes the
last-3 rotation: doge tsmom / sui lowvol-breakout / sei flush).

Mechanism: forced-seller overshoot + passive liquidity-provision premium.
Why persists: behavioral (retail panic-sells the low) + capacity (HLP/DCA
refill is slow, multi-day).

Pre-registered variants (CAP 5, will not exceed):
  V1 SOL enter0.25/exit0.75   (base, mirrors surviving BtcCLV)
  V2 SOL enter0.20/exit0.80   (tighter tails)
  V3 SOL enter0.30/exit0.70   (looser)
  V4 ETH enter0.25/exit0.75   (cross-market robustness)
  V5 BNB enter0.25/exit0.75   (cross-market robustness)

OOS window (FROZEN now, before touching data):
  full: 2023-11-01 -> 2026-03-15   (end >=90d before today 2026-06-23)
  IS:   2023-11-01 -> 2025-08-31
  OOS:  2025-09-01 -> 2026-03-15

Decision rule: submit the single best variant only if net-of-fees Sharpe is
>=0.5 in BOTH IS and OOS halves. Otherwise no-sub.
