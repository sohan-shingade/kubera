# Pre-registration — so 2026-06-18 — alt weekly overreaction reversion

**Theme:** time-series weekly mean-reversion (overreaction fade). NOT in last-5 (trend/dip-bounce/funding-slope/calendar).
**Market:** single alt perp, NOT BNB/LINK/AVAX/ETH (last-3 rotation). Prior favorite = TIA (memory: TIA 168h legs revert not continue). Backup scan over XRP/SUI/OP/INJ/DOGE allowed as mechanism confirmation.

**Claim:** An alt perp that moves sharply over a trailing ~7-day window overshoots and reverts over the next few days; a contrarian position earns the reversion net of fees+funding.

**Mechanism:** retail extrapolation + perp leverage push price past fundamentals over ~1wk; marginal buyer = funding-paying levered longs (or panic shorts). Basis/arb desks are capacity-limited in mid-cap alts and complete repricing over ~2-3 days. Friction = funding asymmetry + slow arb capital.

**Why persists:** behavioral (extrapolation bias) + capacity (arb desks size-limited in mid-cap alts; not worth the largest desks' risk budget).

**Pre-registered OOS window:** chronological second half of each market's cached span is OOS; IS = first half. Frozen now. (Bridge also computes its own oos_sharpe on the full window.)

**Pre-registered variants (CAP 8, will not exceed):**
- lookback L ∈ {120h, 168h, 240h}
- entry threshold |z| ∈ {1.0, 1.5}
- exit when |z| < 0.25 (state machine, fixed)
- = 6 param combos on the ONE chosen market.
- related_signals_tried reported honestly = total combos × markets actually bridged.

**Kill rules:** if numpy split-half screen shows sign-flip IS↔OOS or gross-negative, abandon market. Submit only if bridge net OOS ≥ 0.5, trades ≥ 50, turnover 20–500x, dd within rails, deployment ≥ 30%, reproducible across 3 fresh processes.
