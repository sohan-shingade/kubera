# Pre-registration — Alt Frog-in-the-Pan momentum (alice, 2026-06-13)

**Theme:** cross-sectional momentum REFINEMENT (information discreteness). NOT funding-slope / capitulation / trend — clean vs last-3 rotation (SOL funding-slope, XRP capitulation, ETH Donchian-trend). Market = 16-name alt panel (not SOL/XRP/ETH-single).

**Claim (one sentence):** Among alt perps, cross-sectional price momentum persists out-of-sample only in names whose formation-window path was SMOOTH (low information discreteness); long the smooth-winners / short the smooth-losers earns net-of-fee alpha where raw alt momentum (dead post-Oct-2025) does not.

**Mechanism:** Da-Gurun-Warachka (2014) frog-in-the-pan. Information arriving in many small continuous increments (smooth path) is under-reacted to by limited-attention retail — the dominant flow in small-cap alt perps — because no single move is salient enough to trigger a position change. Information arriving in few large jumps (discrete path) is salient, fully/over-priced immediately, and shows no continuation. Frictions: scarce attention (behavioral), and small alt-perp notional too thin for large stat-arb desks (Wintermute/GSR) to arb the under-reaction away (capacity).

**Why persists (behavioral + capacity):** limited attention is a stable cognitive constraint, not an arbitrageable mispricing of a known asset; and the names where the effect is strongest are precisely the low-ADV alts that arbitrage capital ignores. Both stick.

**Signal construction (daily grid, aggregated in-strategy from hourly so hourly re-runs are identical):**
- Formation window W days. daily log returns r_1..r_W.
- PRET = sum(r). pos = frac up-days, neg = frac down-days.
- ID = sign(PRET) * (neg - pos).  Smooth trend (up or down) -> ID < 0; jumpy -> ID >= 0.
- Eligible = names with ID <= panel-median ID (the smoother half).
- Among eligible: LONG top-K by PRET, SHORT bottom-K by PRET. Equal-dollar, dollar-neutral, gross=0.40, rebalance 168h.

**Distinct from book:** BAB ranks by beta; PCA-resid ranks by factor residual; resmom ranks by beta-residual momentum. FiP ranks by RAW momentum but GATES on path smoothness — a different signal axis (path shape, not residual).

**Pre-registered variants = 4 (cap, will NOT exceed):**
- W in {336h=14d, 504h=21d}  x  K in {2, 3}.
- Fixed: rebalance=168h, gross=0.40, ID-eligibility = below-panel-median, MIN_NAMES=8.
- Bonferroni n=4 -> target IS t-stat ~2.5.

**Pre-registered OOS window (frozen):** bridge full-window net rf-adj Sharpe over 2023-11-01 .. 2026-03-13 (end >=90d before today 2026-06-13). PLUS manual date-split honesty check: IS = 2023-11-01..2025-05-31, OOS-split = ~2025-06-01..2026-03-13. Report both; headline = bridge full-window net (matches firm convention, see soaltbab0612).

**Kill rules:** if bridge trades==0, or full-window net oos_sharpe < 0.3, or OOS-split flips sign -> DO NOT SUBMIT, write mined-out note.
