# Pre-registration — SUI funding-confirmed overreaction reversion (2026-06-30)

**Claim:** SUI-PERP short-horizon (3h) price thrusts mean-revert over the next 24h
ONLY when trailing funding-z simultaneously confirms crowded leverage; naive
unconditional thrust-fade loses because alts trend.

**Mechanism:** SUI is a thin, narrative-driven L1 perp (Move-VM ecosystem hype
cycles). Leveraged retail + momentum flow builds the crowded side; funding is the
price they pay. Funding-z extreme co-occurring with a price thrust = fee-
insensitive momentum chasing (behavioral overshoot), not informed flow. Basis/
liquidation desks lean against it over the funding cycle -> reversion.

**Why persists (behavioral):** crowd is fee-insensitive momentum retail; the desks
that fade it are capacity-limited and only lean when the funding tax makes carry
attractive, so the overshoot is not fully arbed intra-cycle.

**Principled transfer (NOT a scan):** direct transfer of approved sig_tiafundrv629
(TIA funding-confirmed reversion, OOS 1.45, gate load-bearing). SUI and TIA share
participant base (newer-L1 narrative perps, leveraged retail, HL funding on-grid).
SUI carries no booked reversion strategy. SEI/INJ excluded a-priori: no HL funding
series -> gate is dead -> 0 trades.

**Pre-registered variants: 6 total.** Grid on the two load-bearing knobs only:
  z_thresh in {1.0, 1.5}  x  fund_k in {0.5, 1.0, 1.5}
All other params frozen at TIA-inherited values: thrust_lb=3, vol_lb=168,
fund_lb=336, hold=24, capital_frac=0.28. NO sliding after seeing IS.

**Pre-registered OOS window (frozen):** bridge default IS/OOS split over
2023-11-01 -> 2026-03-31 (end = today-90d). OOS = final ~30% contiguous.

**Kill rule:** if bridge OOS net-of-fees < 0.3 or trades < 50 -> DO NOT SUBMIT.
