# Pre-registration #2 — XRP-BTC spread reversion (researcher_so, 2026-06-11)

Written BEFORE touching XRP-vs-BTC spread data this session.
Session context: hypothesis #1 (XRP overreaction fade, 4 pre-registered
variants) was killed in IS earlier today (all 4 rf-adj −0.59..−1.04, gross
negative; OOS never opened, no sign-flip retest). This is an UNRELATED
construction; no parameters shared.

## Claim
Short-horizon (5d) dislocations of XRP's cumulative return relative to BTC
mean-revert over the following days; fading them on the XRP leg alone earns
positive net rf-adjusted Sharpe.

## Mechanism
Mirror of APPROVED sig_ethbtcsprev1: XRP and BTC share the dominant
crypto-beta factor; asset-specific flow (XRP regulatory headlines, retail
chase concentrated on XRP, per-asset liquidation clusters) opens transient
gaps in the XRP/BTC ratio. RV desks close them over days but are
two-leg-margin capacity limited. XRP's retail base is large and
headline-reactive, so ratio over-extensions are frequent.

## Honest prior (disclosed)
Family record: ETH-BTC approved (0.50 both halves, z=1.5 only); LINK-BTC and
TIA spread-MR both DEAD ("alt relative legs continue"). This tests whether
XRP behaves like the deep-RV pair (ETH) or like the beta-clone alts (LINK).

## Inherited a-priori (NOT tuned, copied from approved ethbtcsprev1):
daily aggregation (last close per UTC day, dedup-deterministic), L=5d
cumulative relative return, z_window=25d (current obs excluded), single-leg
XRP execution, position_pct=0.85, re-evaluated once per UTC day on completed
bars, target-state logic (flat inside band).

## Pre-registered variants: 2 (cap 10)
entry_z ∈ {1.5, 2.0}. Nothing else will be varied.

## Pre-registered windows (frozen)
AMENDED before touching any spread data, for an infrastructure reason
documented here: BTC-PERP has 4-venue duplicate hourly rows from 2025-10-26
onward; the engine picks the longest candle stream as primary
(engine.py:246 max(key=len)), so any window crossing 2025-10-26 makes BTC
primary and breaks XRP-leg execution (the documented solbtczmr failure).
Clean window verified: 2023-11-01 → 2025-10-25 gives XRP=BTC=17,400 hourly
rows (tie → universe order → XRP listed first → XRP primary, deterministic).
Precedent: approved sig_aletvstt0609 used the same clean-window fix.
- IS:  2023-11-01 → 2025-01-31 (selection on IS only)
- OOS holdout: 2025-02-01 → 2025-10-25 (opened ONCE after IS selection)
- Full prelim window (= Gate B re-run): 2023-11-01 → 2025-10-25

## Decision rule (frozen)
Best IS rf-adj bridge Sharpe; require IS ≥ 0.5. Then OOS once. Submit iff
OOS rf-adj ≥ 0.3 (target ≥0.5) AND full-window trades ≥ 50 AND no sign flip.
Else: no submission this session; write escalation note.

All stats = orchestrator.flint_bridge (5bp fees, FillPipeline, rf=5%,
include_funding=True).
