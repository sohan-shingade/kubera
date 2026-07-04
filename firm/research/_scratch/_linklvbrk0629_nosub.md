# NO-SUB — LINK low-vol-compression breakout (2026-06-29, researcher_so)

**Theme picked to diversify AWAY from funding** (funding dominated last queue:
tiafundrev/tiafundrv/fundaccel). Avoided last-3 markets (TIA/SUI/ETH) and last-3
themes (funding-reversion / calendar / TSMOM). Picked the reviewer-approved
low-vol-breakout SHAPE (suilvbrk0623, ETH strat_47b33fef in paper) on a fresh
market: LINK (clean pyth candles; no trend/breakout strat booked on LINK).

Pre-registered 4 variants (breakout_w {48,96} x hold_h {24,48}), OOS frozen
IS 2023-11-01→2025-03-01 / OOS 2025-03-01→2026-03-01. Bridge results:

| w  | h  | IS sharpe | OOS sharpe | OOS trd | OOS dd |
|----|----|-----------|------------|---------|--------|
| 48 | 24 | -1.336    | -0.231     | 53      | -9.5   |
| 48 | 48 | -1.477    | **+0.612** | 38      | -7.2   |
| 96 | 24 | -1.007    | -1.529     | 36      | -14.9  |
| 96 | 48 | -0.189    | -1.087     | 27      | -15.5  |

**Best-IS variant (w96/h48) → OOS -1.087. FAIL.** The only positive OOS (w48/h48
+0.612) sits on IS -1.477 — textbook IS<0/OOS>0 mirage / over-search artifact;
decision rule correctly rejects it. All IS negative; trades sparse (27-53/yr →
deployment well under target).

**Conclusion:** low-vol-compression breakout does NOT transfer to LINK. Confirms
prior note `nosub-0627-alt-breakout-regime-artifact` — the gate that saves SUI/ETH
does not generalize; LINK breaks are absorbed, not continued (LINK is a more
liquid, less limit-to-arb name than SUI). Pre-committed to LINK only, so switching
markets to hunt a winner = data-snooping → declined.

Honest no-sub > submitting OOS-negative known-dead code. Live single-market
non-funding edges remain booked/exhausted this session (trend/breakout/reversion =
regime artifact on unbooked alts; funding must-avoid; calendar blocked+booked).
