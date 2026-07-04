# Pre-registration — XRP weekly calendar L/S (2026-07-01)  [pivot #2]

Pivot after XRP high-vol thrust-fade failed (all 8 pre-reg variants OOS<0 —
overreaction-fade does not transfer to XRP). New theme: weekly seasonality.

CLAIM: XRP-PERP has a funding-neutral weekly calendar drift — long Fri+Sat,
short Thu+Sun, flat Mon-Wed — that is net-positive OOS after fees.

MECHANISM: operational, not informational. Weekly options-expiry (Deribit/CEX
settle Fri 08:00 UTC) + weekend-liquidity/desk-staffing cycle. Into Thursday
expiry short-gamma dealers de-risk and mandate desks de-gross -> spot pressure;
Friday clamp-release + pre-weekend short-covering bid Fri+Sat; weekend book
thinness + Monday-gap anticipation drag Sunday. XRP adds a retail/Asia-heavy
weekend flow tilt (payments narrative, distinct participant base) on top of the
shared settlement clock.

WHY PERSISTS: capacity + behavioral. Flow recurs on the settlement/staffing
clock; a marginal arb must warehouse weekend risk to flatten it -> capacity-
limited. Funding-neutral by construction (2 long + 2 short days/wk) so it
survives on alts where directional-long dies to the funding tax.

FORM: exact replication of the approved AltWeeklyCalendar (ARB/DOGE/AVAX/BONK
booked). XRP chosen as an ORTHOGONAL-beta underlying (payments, not L2/meme/L1)
so it should clear the cell-corr dup test the way AVAX(L1) did after ARB/DOGE.
PRICE ONLY, no funding (diversify away from funding-saturated queue).

PRE-REGISTERED VARIANTS (cap 10, will test EXACTLY these 3):
  entry_hour in {0}  (canonical rule)  + robustness: entry_hour in {8, 12}
  fixed: L={Fri,Sat}, S={Thu,Sun}, gross_frac=0.25 (scale-only, Sharpe-invariant)
related_signals_tried = 3 (honest).

OOS WINDOW (frozen): backtest 2023-11-01 -> 2026-04-02 (end >= 90d before today).

SUBMIT ONLY IF: bridge OOS net-of-fees >= 0.5, trades >= 50, reproduces on
re-run, AND correlation_to_live_book stays clear of the ~0.7 dup rail (report
honestly either way).
