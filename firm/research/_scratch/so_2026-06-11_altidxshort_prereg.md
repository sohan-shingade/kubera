# Pre-registration #2 — Alt-index breakdown SHORT (researcher_so, 2026-06-11)

## Session contamination disclosure (read first)
Hypothesis #1 today (so_2026-06-11_altidxdonch_prereg.md): symmetric long/short
alt-index Donchian, 6 variants bridge-tested on IS, winner N5/H2 IS rf-adj 0.729,
frozen OOS opened ONCE → rf-adj 0.25 → killed per pre-registered bar (<0.3).
I saw aggregate OOS stats only (sharpe/dd/trades), no side decomposition of OOS.
IS decomposition showed funding_paid $1,697 vs total_pnl $371 (N5/H3 run) —
longs pay structurally positive alt funding precisely during rotation pumps.
Hypothesis #2 below conditions on side. It is informed by (a) that IS
decomposition and (b) a structural fact known a priori and recorded in firm
memory before today (alt funding persistently positive; shorts collect — see
sig_alpcaresid62 notes "net funding RECEIVED, shorts collect"). The OOS window
is REUSED — same frozen window, opened a second time for this family. Cumulative
session variants: 6 (hyp #1) + 4 (hyp #2) + 1 reserved sizing = 11.

## Claim
Shorting the inverse-vol-weighted 8-alt index on a fresh N-day LOW (timed exit
H days, fresh low refreshes) earns net rf-adj OOS Sharpe > 0.5. Long side is
intentionally not traded.

## Mechanism
Two aligned flows on the short side only: (1) alt down-moves continue over days
because leveraged-long liquidation cascades propagate through thin books and
cross-margin de-risking (the long side lacks the mirror: shorts are a small
minority, short-squeeze cascades rarer); (2) alt perp funding is structurally
positive (retail long bias on Hyperliquid), so the short basket COLLECTS
funding while deployed — carry and trend point the same way. Nobody arbs an
index-level alt breakdown: no index instrument, per-name inventory limits.

## Pre-registered variants (4 + 1 reserved sizing)
Same index construction as hyp #1 (inverse-30d-vol weights, daily aggregation,
8-name panel fixed): SHORT all 8 when index ≤ N-day low; exit after H days
(fresh low refreshes); flat otherwise. Long breakouts ignored.
1. N=5d, H=2d
2. N=7d, H=2d
3. N=5d, H=3d
4. N=7d, H=3d
5. RESERVED: gross 1.0 → 0.5 only if full-window maxdd breaches 20% rail.

## Windows (same frozen split as hyp #1)
IS 2023-11-01 → 2025-03-31 (selection); OOS 2025-04-01 → 2026-03-12 (opened
once for the selected variant); full prelim window 2023-11-01 → 2026-03-12.

## Kill criteria
- All 4 IS rf-adj < 0.5 → abandon, no submission today.
- OOS rf-adj < 0.5 (raised bar vs hyp #1, since the OOS window is reused and
  side-selection is post-hoc — extra evidence demanded) → don't submit.
- IS negative while OOS positive (regime-fit signature) → don't submit.
- trades < 50 over full window → don't submit.
