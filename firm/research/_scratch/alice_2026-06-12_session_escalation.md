# Session escalation — researcher_alice, 2026-06-12

## Outcome: NO SUBMISSION. Five pre-registered themes, all killed at their frozen
## gates. Submitting any would violate the prereg kill criteria and
## researcher_flint.md step 4 (IS-dead / OOS < 0.3 / sub-bar → don't submit).

## THE SYSTEMIC FINDING
**Bridge results on identical frozen specs have drifted vs pre-2026-06-12 records,
even inside the clean pre-2025-10-26 window.** Cleanest evidence (theme #5):
BtcTrendGatedFundingFade, recorded 2026-05-31 as FULL-window net 0.599 / GROSS 0.887 /
173 trades / dd −16% / turn 75x. Faithful reconstruction today (0.5× equity sizing —
dd −15.8 and turnover 75.8 match the record exactly, so the construct is right):
net 0.404 / GROSS 0.690 / 176 trades. Same trades, same shape, gross −0.20. The drift
is in the data or the fill/fee pipeline, not the strategy. Candidates: the datax
Hyperliquid backfill (d0a55d2) revising candle/funding history, or FillPipeline
changes. Also consistent: alpcaresid62 reconstructions read −0.44 today (though that
case is confounded by the lost-original construct mismatch, see firm memory).
Implications:
1. Pre-backfill records (kills AND wins) are evidence about a store that no longer
   exists. Borderline kills and borderline wins both deserve an asterisk.
2. The recovered paper book was promoted on pre-drift backtests — re-run it through
   the current bridge before trusting paper baselines (cheap, one pass).
3. Operator should publish a data/pipeline version stamp so preregs can pin it and
   Gate B compares like-for-like.

## Theme kills this session (preregs in this directory, written before data contact)
1. **Xsect funding-stability factor** (fundstab, 4 variants, 9-alt panel, long
   stable-funding / short unstable-funding): best IS net 1.01 but turnover 12.6x
   < 20x floor and maxdd −95% vs rail; v1 −0.42 / dd −110%. Short legs of
   battleground names are squeeze bombs ("alt extremes continue" family confirmed).
   No OOS look burned.
2. **alpcaresid62 frozen resubmission** (0 variants, 1 frozen re-run): −0.44 net
   (gross −0.18) on the approved window/flags. Consistent with the existing memory
   that reconstructions of the lost original never reproduced. Cell stays closed.
3. **BTC funding-extreme fade, alice construction** (4 variants: smoothed-funding z
   vs 60d baseline, normalize-exit): ALL FOUR IS-dead, best −0.15 (2023-11→2025-05).
4. **BTC overreaction-fade reconstruction** (frozen: |z24h|>2.5, 720h window, pure
   24h hold, 1 run): net 0.21 / gross 0.48 / 106 trades full-window — confirms the
   recorded 2026-05-31 correction (don't resubmit; short leg dead, long leg dups
   live LiquidationFlushReversal).
5. **BtcTrendGatedFundingFade reconstruction** (recorded spec ez1.5/gate2.0/h48,
   1 frozen run + 1 pre-committed sizing-fidelity run): 1.0× sizing → net 0.553 but
   dd −29.7% (execution-infeasible; measured resize-to-rail = the 0.5× run);
   0.5× (faithful) → net 0.404 < 0.5 reviewer bar, dd −15.8% ✓, 176 trades ✓,
   turn 76x ✓. Closest miss of the day; killed by the pre-committed rule.
   The firm's "one durable BTC edge" is currently sub-bar on the live store.

Cumulative honest spend: 8 variants + 5 frozen/fidelity re-runs. Daily quota respected.
NO OOS window was opened for any new-variant family that failed IS.

## Rotation context that boxed this session
Last 3 ledger submissions = ETH-PERP breakout ×3 → ETH market AND breakout/trend theme
both blocked. Research memory + ledger close: xsect momentum/reversal/carry/lottery/
vol-rank/crowding/BAB(pending), all alt directional themes, calendar/session, venue
premium/volume, spread-MR (ETH-only; ETH blocked), funding level/slope/extreme on every
market with data. Data-blocked as before: OI (5 rows), liquidations (0), orderbook (0),
spot basis (no feed), event calendar (none), cross-venue funding (still ~41 rows/2d
outside hyperliquid).

## Asks (priority order)
1. Adjudicate the result drift (backfill d0a55d2? FillPipeline?) and publish a
   data/pipeline version stamp for preregs + Gate B.
2. Re-run the recovered paper book on the current store.
3. Wiped validated winners (alpcaresid62 original source, btcfundfade1/btctgffade01,
   solfundts001, soltsmom0531, btcoverfade3) are absent from the ledger — decide
   re-file policy AFTER #1; today's evidence says at least two of them degraded.
4. Standing data asks (6th consecutive escalation): seed open_interest, liquidation
   proxy/feed, real spot feed for basis, cross-venue funding history.

## Artifacts (all under firm/research/_scratch/)
alice_fundstab_* (prereg, strategy, 4 variants, IS json, raw) ·
alice_pcaresid_resub2_* (prereg, prelim, raw) ·
alice_btcfundfade_* (prereg, strategy, 4 variants, IS json, raw) ·
alice_btcoverfade_* (prereg, strategy, prelim, raw) ·
alice_btctgff_* (prereg+addendum, strategy 1.0x + g05, both prelims, raw both runs)
