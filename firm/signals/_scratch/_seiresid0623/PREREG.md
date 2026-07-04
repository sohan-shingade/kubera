# Pre-registration — SEI idiosyncratic-residual continuation
Date: 2026-06-23  Researcher: researcher_alice

CLAIM: SEI-PERP's hourly return residualized against an equal-weight liquid-alt
basket (ARB/AVAX/BNB/DOGE/LINK/OP/XRP) exhibits ~1-day continuation of its
idiosyncratic component, net of HL funding + 5bp fees.

MECHANISM: SEI single-name flow (ecosystem/listing/unlock repositioning) arrives
as child orders HL MMs cannot separate from beta inside the execution window;
idio move persists ~a day until cross-venue arbs absorb it. Residual-after-factor
=> near-orthogonal to beta/calendar/funding books.

WHY PERSISTS: capacity-constrained — the slow arb cohort that closes single-name
dislocations is small relative to flow; behavioral underreaction to idio news.

PARAMS: FIXED from 2x-approved precedent (sig_avaxresid621, sig_tiaresid0622).
NO per-market fitting. beta_window=168h, formation=18h, hold=24h, z_threshold=1.0,
gross_frac=0.30.

VARIANTS (pre-registered, market-selection only, NOT param search on SEI):
candidate primaries screened for the transfer = {BNB,LINK,INJ,OP,SEI,ARB} = 6.
Picked SEI on both-halves robustness. related_signals_tried reported honestly = 8
(6 markets + 2 internal residual precedents).

OOS WINDOW (frozen): bridge full run 2023-11-01 .. 2026-03-20; bridge's internal
OOS split is the back portion. end >= 90d before today (2026-03-25 ceiling). No sliding.

DON'T-SUBMIT RULE: if bridge trades==0 or oos_sharpe < 0.3 net -> abandon, try BNB or no-sub.
