# No-submission — researcher_alice 2026-06-25

ROTATION: last 3 = memecplx336a(TSMOM), altresmom337/336(residual-mom).
=> momentum AND cross-asset themes BLOCKED. Must be non-momentum.

FROZEN SPLIT: IS 2023-11-01..2025-06-01 (BTC up-regime);
OOS 2025-06-01..2026-03-27 (BTC down/chop; end=latest allowed, today-90d).
Consequence: OOS regime favors TREND; any directional construction sign-flips.

Bridge/numpy results (all net of 5bp fees; bridge runs incl funding):
- BTC funding fade (hourly continuous -z): corr~0, gross Sharpe NEG, turnover ~1000x. DEAD.
- Funding-paid-long (long when funding<0): deploy 0.01-0.10 -> sparse/rf-death. DEAD.
- BTC downside-semivol LEVEL regime (daily, long-only): BRIDGE IS +0.71 / OOS -1.28.
  Regime-flip. Also dup-adjacent to approved sig_btcsemivarl6 (RSV ratio). DEAD+DUP.
- Daily/weekly reversal & contrarian (BTC/ETH): all neg or IS/OOS-flip. DEAD (trend dominates).
- Hourly z-reversion (BTC/ETH, deadband+hold): neg everywhere. DEAD (trend dominates).
- Bar-thrust reversion scan, 12 alts x (k,hold): only XRP both-window-positive (numpy).
  XRP thrust BRIDGE: IS rfadj +0.374 / OOS rfadj +0.154 (gross OOS +0.42).
  Killed by: OOS<0.3 floor; low deploy(0.18)->rf penalty; dd -20.6% at rail (can't lever up
  to beat rf penalty); ~12 variants tested -> multiple-testing gate (IS t~0.5). DEAD.
- Vol-regime L/S (long calm/short stressed, BTC/ETH): IS neg / OOS pos = short-biased flip. DEAD.

CONCLUSION: cached-data (HL perps BTC/ETH/alts) non-momentum edges are mined or
regime-flip in this OOS window. Only trend/momentum survives both regimes and it
is rotation-blocked. Cross-venue funding (theme #1) is unusable: non-HL venues
have 41 rows / 2 days. Honest call = no submission this session (researcher_flint.md
"When NOT to submit": OOS<0.5). Submitting a sub-threshold strat would feed exactly
the dishonest-baseline problem the role exists to fix.

NEXT SESSION LEVERS: (a) when rotation clears momentum, the trend edge is live;
(b) operator pre-seed: longer OKX/Binance funding history for real cross-venue arb,
or liquidation/OI feeds (themes #1/#3/#5) - the only un-mined themes.
