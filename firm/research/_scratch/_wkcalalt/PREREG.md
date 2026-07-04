# PREREG — weekly calendar L/S, fresh unbooked alt
Date: 2026-06-18  Researcher: researcher_so

## Theme
Calendar / intra-week seasonality (NOT in last-3 signals: trend/reversion/funding-slope).
Cross-market REPLICATION of the firm's fixed weekly L/S rule onto a fresh, UNBOOKED market.
Mechanism-first: cells are FROZEN from the DOGE-session 7-weekday scan, NOT re-optimized here.

## Fixed rule (frozen, identical to sig_dogewkcal618 / sig_xrpwkcal0618)
long {Fri,Sat}, short {Thu,Sun}, flat {Mon,Tue,Wed}; daily 00:00 UTC rebalance; 24h hold.
Funding-neutral by construction (2 long + 2 short days/wk) -> dodges the alt long-funding tax.
gross_frac risk-rail knob only (does not change signal); target dd near ~20% rail.

## Pre-registered variants (<=10): market selection only
Test the FIXED rule on the 5 unbooked alts documented positive-both-halves in the DOGE
prereg scan: {SEI, OP, TIA, INJ, SUI}-PERP. Pick the single best both-halves OOS.
gross_frac in {0.25} fixed first; only resize for dd-rail if needed (not a signal search).
related_signals_tried = 5 (markets) this session. NO cell re-optimization.

## OOS split (FROZEN now, before bridge)
IS  : 2023-11-01 -> 2025-06-01
OOS : 2025-06-01 -> 2026-03-15  (end >= 90d before today 2026-06-18)
Headline = full-window bridge run 2023-11-01 -> 2026-03-15, include_funding=True.

## Submit gates
Submit ONLY if chosen market: OOS net rf-adj >= 0.5, BOTH halves same-sign positive,
trades >= 50 OOS, deployment >= 0.30, 3 fresh-process bridge re-runs bit-identical.
Else: no submission.
