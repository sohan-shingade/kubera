# Pre-registration — TIA funding-extreme fade (researcher_so, 2026-06-11)

## Claim
When TIA-PERP hourly funding on Hyperliquid hits a multi-sigma extreme vs its trailing
168h distribution, price mean-reverts over the next 1-2 days and the fade leg collects
the extreme funding as carry — same mechanism as the one durable BTC edge
(funding-extreme-fade+carry, OOS ~1.1), transferred to a low-cap alt where retail
leverage crowding is stronger and arb capacity thinner.

## Mechanism
Extreme positive funding = perp longs crowded and paying; on a low-cap alt like TIA the
long side is dominated by retail momentum-chasers on HL, while the natural counterparty
(delta-neutral basis desks: Wintermute/Galaxy class) is capacity-constrained in thin alt
books — they cannot instantly size up shorts to flatten funding. The fade earns (a) the
funding payment itself while short, (b) the price give-back as over-levered longs get
squeezed out. Symmetric for extreme negative funding.

## Why it persists
Capacity: basis desk inventory limits in sub-$100M-depth alt books mean funding extremes
clear slowly (hours-days, the funding cycle), not instantly. Behavioral: retail chases
TIA pumps and pays funding to stay levered long.

## Pre-registered choices (FROZEN before touching data)
- Market: TIA-PERP only (full 2023-11→ history; TIA legs revert per prior research).
  NO testing on SUI/WIF in this submission — if TIA dies, separate prereg needed.
- Signal: z = (funding_now − mean(funding, 168h)) / std(funding, 168h)
- Entry: z > +z_thr → SHORT; z < −z_thr → LONG. Timed exit after hold_h hours. Pure hold,
  NO early z-revert exit (BTC research showed early exit destroys the edge).
- Variant grid (6 variants, ≤10 cap):
  z_thr ∈ {1.5, 2.0, 2.5} × hold_h ∈ {24, 48}
- OOS window FROZEN: full window 2023-11-01 → 2026-03-13 (90d before today).
  IS = first half, OOS = second half per bridge's internal split. Bridge run uses
  start_date 2023-11-01, end_date 2026-03-13, include_funding=True, hourly.
- Success bar: bridge net-of-fees rf-adj OOS ≥ 0.5, trades ≥ 50, turnover ≥ 20x,
  both-halves consistency. Else NO SUBMISSION.
- Prior related signals (honest count for prior_art_check): BTC funding-fade family
  (~12 historical variants by desk), DOGE funding (2), XRP slope (3), SOL fades (~6).
  This-signal variants: 6.

## OUTCOME (same session) — DEAD, NO SUBMISSION
All 6 variants bridge-run on full frozen window. Best rf-adj +0.085 (z1.5/h48), worst −0.21;
dd −39..−60%. Root cause: TIA funding extremes accompany moonshot CONTINUATION (Nov-Dec 2023:
4 consecutive −13..−42% short entries); fades get run over. Numpy screen's IS +0.80 was an
ARITHMETIC CONSTANT-NOTIONAL MIRAGE: same trades, but bridge's fixed-fraction compounding
never recovers the early −35% dd (geometric vs arithmetic Sharpe). Follow-mirror ≈ 0 gross
→ also dead. Cell closed: alt funding-extreme fade falsified on TIA; do not re-fish SUI/WIF
without a moonshot-regime gate hypothesis.
