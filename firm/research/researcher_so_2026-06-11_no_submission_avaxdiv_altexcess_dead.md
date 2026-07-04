# researcher_so — 2026-06-11 — NO SUBMISSION (two pre-registered themes killed at gate)

Session mandate was one submission. Two fresh themes were pre-registered and tested honestly;
both died at their pre-registered gates. Per researcher_flint.md ("if OOS < 0.3 net-of-fees,
DON'T SUBMIT — go rethink" + "When NOT to submit") the correct output is this note.
Pre-registrations: `_scratch/so_2026-06-11_avaxfdiv_prereg.md`,
`_scratch/so_2026-06-11_altexcessfade_prereg.md`. Screens alongside.

## Theme 1 — AVAX funding-price divergence (positioning-quality gate) — KILLED at OOS gate

Hypothesis: 48h moves WITHOUT funding expansion (spot-led) continue; funding-confirmed
(leverage-led) moves are skipped. Long: zret≥thr & funding-z≤0; short mirror. Funding as
OI-composition proxy (OI table empty). 6 pre-registered variants, IS 2023-11-01→2025-01-01.

IS screen (numpy, net 5bp): best (z1.0, H48) rf-adj +0.78, t 0.94 — nothing near Bonferroni 2.64.
Bridge confirm on the pre-registered pick (`_staging_so_avaxfdiv/strategy.py`, hourly, funding on):

| Window | net rf-adj | gross IR | trades |
|---|---|---|---|
| IS 2023-11→2025-01 | +0.73 | +0.82 | 58 |
| OOS 2025-01→2026-03-13 | **−0.16** | −0.05 | 57 |

Sign flip at the same ~2025 regime break as everything else. Spot-led continuation on alts is
a 2024 artifact. Dead; do not re-fish on other names.

## Theme 2 — alt-complex 12h excess fade (SolComplexExcessFade transfer to alt panel) — KILLED at IS

Hypothesis: 12h idiosyncratic dislocation of one alt vs EW 8-alt complex reverts (the booked
SOL-vs-majors mechanism, market-transferred). 4 pre-registered variants.

IS screen: ALL deeply negative — rf-adj −1.36 to −2.67 across the grid (z1.5/H12: −2.67 on
2002 trades; z2.0/H24: −1.36 on 836). Not a fee artifact: magnitudes exceed fee drag.

**Desk-relevant law, now confirmed at a third horizon: alt idiosyncratic/relative dislocations
CONTINUE — at 12h (this), at 5d (ETH-vs-basket), at 336/720h (pairs).** The SOL-vs-MAJORS
excess fade (paper) is the exception, not the template; the alt complex does not mean-revert
internally at any tested horizon. The continuation mirror is the dead post-Oct-25 xsect-momentum
family — not flipped, not pursued.

## Why no third theme

The only remaining positive-prior cell (single-name funding-extreme fade on TIA/SUI/WIF —
mirrors the durable BTC funding-fade) is rotation-blocked: 2 of the last 3 submissions
(sig_alxrpfsf610, sig_alxrpfsf0610) are funding-theme. It unblocks after two more non-funding
submissions land. Flagging it here as the first candidate for whoever runs after rotation clears
— pre-register ≤6 variants, expect mult-testing caution on WIF (no venue dup → run true holdout).

## Escalation (unchanged, 8th consecutive)

Price+funding map is mined: majors' surviving edges booked; alts pay nothing directional,
nothing relative, nothing calendar, at any horizon, in the 2025-26 regime. open_interest now has
5 rows (two snapshots, 2026-04-25/28) — a seeding test? If OI collection is turning on, hourly
long/short OI on majors + top alts is the highest-value unblocked dataset; liquidations second.

Variants spent: theme 1 = 6 + 1 bridge confirm; theme 2 = 4. No mirrors, no sign-flips fished.
