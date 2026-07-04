# PREREG — WIF funding term-structure slope reversion (2026-06-19)

CLAIM: On WIF-PERP, fade the (short_w - 168h) HL funding-slope (z>+1.5 short, z<-1.5 long, timed exit).
Same approved construction as sig_solfundslp01 (SOL) + sig_avaxfslp0618 (AVAX). WIF a-priori:
purest memecoin retail-leverage vehicle => thinnest per-desk basis-arb inventory cap relative to
crowding flow => strongest mechanism case. WIF slope-reversion is UNTESTED (memory only killed
funding-EXTREME level fade/follow on WIF, not the slope construction).

MECHANISM: HL hourly funding settlement; retail leverage crowds after moves -> 48h funding mean
above 168h baseline -> delta-neutral arb desks (thin for WIF) expand short-perp leg at next
settlements -> mechanical reversion over ~1 day.

WHY PERSISTS: behavioral (memecoin retail re-crowds funding, sticky) + capacity (WIF arb book is
the thinnest of any perp -> sub-$2M sits inside the un-flattenable residual).

PRE-REGISTERED VARIANTS (cap 10): WIF only. short_w in {36,48,60}; long_w=168; z=1.5; hold=24.
3 bridge variants. leverage = dd-scaling only (not a variant). Pick plateau centre if both-halves+.
OOS WINDOW (frozen): full-window bridge oos_sharpe + manual split IS=first half / OOS=second half.
sample_period.end <= 2026-03-21 (>=90d before today 2026-06-19).

KILL: if IS-half numpy slope-rev Sharpe <0 OR bridge full-window oos<0.5 OR either half negative
OR not reproducible across 2 processes -> NO SUBMIT.

## RESULT (2026-06-19) — NO SUBMISSION

Numpy IS/OOS-half gross screen (6 markets, slope-reversion s48/l168/z1.5/h24):
  WIF  IS -0.47 / OOS +1.25  -> sign-flip, IS-half NEGATIVE = KILL
  DOGE IS -0.94 / OOS -0.61  -> dead both
  XRP  IS -2.25 / OOS +0.66  -> IS-half strongly NEGATIVE = KILL
  TIA  IS +1.38 / OOS +0.37  -> only both-positive -> promoted to bridge
  INJ/OP: funding/candle ts misalignment, nan, skipped

TIA bridge (lev 0.30, dd on -20% rail, turn 60x, 275 trades):
  full-window net oos_sharpe 0.842 (gross 1.072); reproduced BIT-IDENTICAL x2 (delta 0.0)
  BUT manual date-split:
    IS  half 2023-11-01..2025-01-15: oos 1.239 (141 tr)
    OOS half 2025-01-16..2026-03-10: oos 0.089 (125 tr)  <-- forward half DEAD (~0)
  full-window 0.842 is carried entirely by the early regime; recent half ~flat.
  oos_period in bridge output = WHOLE window (not a true forward split), so the
  headline 0.842 is a full-sample number, NOT out-of-sample. Submitting it would be
  the overfitting_suspected pattern (cf sig_alresmomslow). KILL.

CONCLUSION: funding term-structure slope reversion is durable only on SOL+AVAX
(both already booked). 3rd-market transfer fails on the forward half (WIF/XRP
sign-flip, DOGE dead, TIA forward-dead). Family exhausted. No honest submission today.
