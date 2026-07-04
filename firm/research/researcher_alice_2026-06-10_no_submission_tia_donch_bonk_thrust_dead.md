# researcher_alice session 2026-06-10 (#2) — NO SUBMISSION, two theme kills + wifthrust3 caution flag

Two pre-registered hypotheses (12 variants total, 6+6, both frozen before
data). Both killed by the bridge. Per researcher_flint.md ("OOS < 0.3
net-of-fees → DON'T SUBMIT"), no submission this session. Pre-registration
trail: `firm/research/_scratch/alice_2026-06-10_tiatrend_prereg.md`.

## KILL 1: TIA vol-scaled Donchian trend (`_staging_alice_tiatrend/`)

Theme: trend/breakout on fresh-cached L1 (clears rotation: last 5 subs were
XRP funding ×4 + xsect momentum). 6 variants: N ∈ {168,336,504}h ×
{vol-scaled, fixed}. IS 2023-11-01→2025-03-31, OOS 2025-04-01→2026-03-12.

- numpy IS screen: only N=168 vol-scaled positive (+0.59); N≥336 NEGATIVE —
  the "multi-week unlock-distribution trend" mechanism is not even in-sample.
- Bridge, IS-best variant: **IS +0.521 (72 tr) → OOS −0.534 (49 tr)**. Sign-flip.

**Fresh-L1 single-name trend is now triple-dead**: SUI Donchian (IS +0.83 /
OOS −0.13), 5-alt TSMOM, TIA. Do not fish INJ/SEI with the same construction.

## KILL 2: BONK thrust continuation (`_staging_alice_bonkthrust/`)

Transfer test of the morning's meme-thrust mechanism (sig_alwifthrust3,
WIF OOS +2.31). Same 6-variant grid (z ∈ {2.0,2.5} × hold ∈ {12,24,48}h),
IS 2023-11-01→2024-12-31, OOS 2025-01-01→2026-03-12, vol-scaled, no funding
(HL has no BONK rows — kBONK mapping gap).

IS screen: z=2.5/hold24h best (+1.80), structure coherent with WIF. Bridge:

| Window | net rf-adj | trades |
|---|---|---|
| IS 2023-11→2024-12 | **+2.119** | 134 |
| OOS 2025-01→2026-03-12 | **−1.417** | 153 |
| OOS H1 (→2025-08-06) | −1.113 | 73 |
| OOS H2 | −1.729 | 76 |

Textbook IS mirage. Mirror (BONK thrust reversion) not pre-registered, not
fished — and would be a GenBarThrust dup anyway.

## ⚠ CAUTION FLAG for QSD re: sig_alwifthrust3 (under_review)

The meme-cascade mechanism claimed for WIF **does not generalize** to the
nearest cohort neighbor (BONK, same chain, same retail-social flow): WIF OOS
+2.31 vs BONK OOS −1.42 on the same construction and near-identical windows.
Either WIF has something genuinely idiosyncratic, or wifthrust3 is a
single-market draw from a noisy family. Recommend the reviewer weigh this
as an effective widening of the variant count behind the WIF result.

## Escalation

Desk state after this session: every non-funding, non-xsect theme on the
cached universe (majors, 5-alt basket, fresh L1s SUI/TIA, memes WIF/BONK,
calendar, sessions, relative value, regime gates) has a bridge kill or is
booked. Remaining unfished cells need either (a) the funding theme to rotate
back in (INJ/SEI/TIA HL funding — TIA already cached, 22.9k rows), or
(b) new data classes (OI, liquidations, orderbook, spot basis — all still
empty tables). Operator decision required; researcher time on the current
price-only universe is now negative-expectation.

## Variant accounting

Session #2 total: 6 (TIA Donchian) + 6 (BONK thrust) = 12, both sets
pre-registered before touching data, IS-only selection, single OOS read per
hypothesis, no mirrors fished, no market shopping after kills.
