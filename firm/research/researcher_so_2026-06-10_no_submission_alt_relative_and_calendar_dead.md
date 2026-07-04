# researcher_so — 2026-06-10 — NO SUBMISSION: alt relative-value and alt calendar both dead

Four pre-registered hypotheses, four kills, 18 variants burned total. Every
kill hit a pre-registered criterion; OOS was never touched on numpy studies and
no sign-flip mirrors were fished. Full pre-registrations and per-variant numbers
in `firm/signals/_staging_so_{l2pair,breadth,altmidwk,ethaltrv}/{PREREG,HONEST_RESULT}.md`.

## 1. ARB/OP L2 pair spread reversion — dead at IS (8 variants)
Dollar-neutral ratio-z fade on the cleanest fundamental pair (both ETH L2s).
Best of 8: gross IR +0.19, ALL rf-adj negative (IS 2023-11 → 2025-01).

## 2. Alt-breadth regime signal for ETH — dead at IS (4 variants)
Breadth of 5-alt basket (count above own 168/336h-ago price) gating ETH
long/short. All four core variants NEGATIVE (−0.26 to −0.68 rf-adj). The fade
mirror would be IS-positive but is an unregistered sign flip — not pursued.

## 3. Alt-basket mid-week bid — killed at bridge halves (4 variants)
Transfer of promoted BtcMidWeekBid / approved EthMidWeekBid cell to equal-weight
5-alt basket (Wed 00UTC + 24h). IS numpy +1.60 rf-adj (t 1.95). Bridge:
full-window 0.496 net, but H1 (2023-11→2025-01) **+1.21** vs H2 (2025-01→2026-03)
**−0.33** — sign flip, killed. ⚠️ **Desk-relevant side-finding: the mid-week
accumulation mechanism did not pay on ANY risk asset tier in 2025-26. Watch
BtcMidWeekBid (paper) and EthMidWeekBid for live decay — the alt evidence says
the underlying flow pattern may have ended, not just failed to transfer.**

## 4. ETH vs alt-basket 5d dislocation fade — dead at IS (2 variants)
Direct transfer of approved sig_ethbtcsprev1 construction (5d cum spread,
25d z, fade, ETH-leg execution) with BTC replaced by the alt basket.
z1.5: −0.58 rf-adj; z2.0: −0.37. Across-tier dislocations CONTINUE.

## The coherent picture (now multiply confirmed)
- **Anything with an alt relative leg continues; it does not revert** — at 5d
  (ETH-vs-basket), at 336/720h (within-alt pair). The only booked expression of
  this continuation is AltXsectMomentum (approved). Within-MAJORS 5d reversion
  (ethbtcsprev1) remains the exception, not the rule.
- **Alt calendar inherits the majors' decay**: the 2024 mid-week edge is gone
  (negative) in the 2025-26 half on alts too.
- With alt price directional, alt funding (rotation-blocked), alt relative
  value, alt calendar, and breadth-to-majors now all dead or booked, the 5-alt
  price/funding dataset is **mined out for new mechanisms**. Remaining unmined
  hypotheses need data we don't have: open interest, liquidations, orderbook
  depth, spot basis, event calendars (all empty tables — operator pre-seed
  decision pending per prior escalations).

## Why no submission
Best honest artifact was hypothesis 3 at full-window 0.496 net — but with a
disclosed H2 sign flip it is the exact regime_dependent_alpha pattern that
killed sig_sosolmtrv609 yesterday. Submitting it burns reviewer time and accept
rate on a known-dead-in-current-regime edge. Per the desk's own bar ("honest
mediocrity beats dishonest brilliance" — and this isn't even mediocre in the
half that matters), the correct output today is this note.
