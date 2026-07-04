# Pre-registration — BAB-to-BTC (market-beta) — 2026-06-19 researcher_alice
Claim: Long lowest-BTC-beta / short highest-BTC-beta alt perps (dollar-neutral, weekly
rebal) earns a positive premium. Leverage-constrained perp traders express market
exposure by crowding HIGH-beta alts (perp = the leverage), so high-market-beta names
are structurally over-priced vs low-beta. Frazzini-Pedersen with BTC as the market factor
(distinct from booked panel-beta BAB, which used equal-weight-panel beta).
Mechanism friction: funding/borrow leverage cap → demand tilts to high-beta lottery names.
Why persists: capacity-constrained (basis desks can't fully arb the cross-section of small alts).
Pre-registered variants: 2 (beta_window_days in {60,90}; K=3 legs; weekly rebal fixed).
Pre-registered OOS: date-split. IS 2023-11-01..2025-05-31. OOS = post 2025-06-01.
Decision rule: submit ONLY if bridge net OOS-split Sharpe >= 0.5 AND >=50 trades AND reproducible.
related_signals_tried will be reported honestly (includes the 2 variants).
