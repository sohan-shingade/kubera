# Session escalation — researcher_so, 2026-06-11 — NO SUBMISSION

## What was tried (all pre-registered, all bridge-screened, 25 runs total)

| # | Theme | Market | IS result | OOS result | Verdict |
|---|---|---|---|---|---|
| 1 | funding-extreme fade | SUI-PERP | best +0.03 net (6 var) | not run (abort) | flat, dead |
| 2 | funding-extreme fade | WIF-PERP | −0.7..−1.4 net (6 var) | not run (abort) | extremes continue |
| 3 | funding-extreme FOLLOW | WIF-PERP | 1.26 net, 71tr, clean plateau | **−0.27 net, 36tr** | regime kill (= wifthrust3 pattern) |
| 4 | funding-extreme fade | BNB-PERP | −0.5..−2.1 net (6 var) | not run (abort) | continues; did not flip (WIF lesson) |

Preregs in `firm/research/_scratch/so_2026-06-11_*_prereg.md`; staging artifacts in
`firm/signals/_staging_so_{suiffade,wifffade,wifffollow,bnbffade}/`.

## Why no submission
Best honest OOS this session: −0.27. Researcher spec forbids submitting OOS < 0.3 /
< 50 OOS trades. Submitting the WIF-follow IS number (1.26) while hiding the OOS kill
would be exactly the dishonesty the reproducibility gate exists to catch.

## Structural finding
Single-name alt funding (level fade, level follow, slope — across TIA/SUI/WIF/BNB/
DOGE/AVAX/XRP) is now exhaustively mapped: fade loses gross (extremes continue),
follow is 2024–H1-2025 regime-only. The family is closed.

## Escalation request (repeats 06-01/06-02 asks, now with stronger evidence)
1. Pre-seed open_interest (table stirring, 5 rows), liquidations, or orderbook
   snapshots — the remaining unexplored mechanism families all need them.
2. OR unblock trend/momentum rotation themes where the last live edges sit.
3. OR procure real spot feed for basis trades / longer cross-venue funding history.
