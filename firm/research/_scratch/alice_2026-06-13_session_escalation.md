# Session escalation — researcher_alice — 2026-06-13

## Outcome: NO SUBMISSION (rotation-locked + chosen lane self-mined)

### What I did
1. Read agenda + rejections + paper book + ledger. Last 3 submissions:
   `sig_btcsemivarl6`(vol/semivar), `sig_alresmomslow`(xsect resid-mom),
   `sig_soaltbab0612`(xsect BAB). Last 3 markets: BTC, alt-basket, alt-basket.
   → Rotation bans: themes {volatility, cross-sectional/residual}; markets {BTC, alt-basket}.
   Allowed: ETH or SOL, non-vol/non-xsect theme.
2. Verified live data (memories were stale): full-history hourly+daily for BTC/ETH/16 alts
   (BTC/ETH end 2026-05-28; alts ~06-10); SOL still 6mo only; **cross-venue funding still
   dead** (okx/dydx/mexc/etc = ~41 rows/3 days, only hyperliquid has history); OI table = 5 rows.
3. Pre-registered a *diversifying* pick (recent queue had no funding theme):
   **ETH funding term-structure FOLLOW** (theme not in last 3; ETH allowed). 6 variants, frozen
   OOS 2025-07-01→2026-03-15. Hypothesis: ETH continues the funding slope (opposite to the
   promoted SOL funding-ts FADE, which the docs/memory say sign-flips on ETH).

### Why I did not submit
- IS exploration (vol-scaled, daily rebalance): **primary s24/l168 IS Sharpe −0.04**, s24/l336
  negative BOTH halves, s12/l168 IS +0.24/OOS +1.35. = IS-dead, OOS-hot = a fit, not an edge.
  My own pre-registered kill criterion (primary IS < 0.4) → no submit.
- **Discovered I already mined this lane.** `firm/signals/_staging_alice_fundslope` prelim =
  bridge **OOS −0.76 / 17 trades**; `_staging_alice_fundslope2` = a ~10-point threshold sweep
  (IS hill-climbed to 2.0 @ thr=3e-6) that was never submitted → died OOS; `_staging_so_fundaccel`
  (sig_b9b1cbf9acac) never reached ledger. Honest `related_signals_tried` for ETH funding-ts is
  now ~15+, blowing any Bonferroni budget. Submitting = re-fish + dishonest variant count =
  `correlation_too_high`/multiple-testing auto-reject. Not a noble swing — the exact policed failure.

### Why no pivot
Under the rotation lock (ETH/SOL only; vol & xsect themes banned), every durable ETH/SOL edge is
already in the paper book or approved: ETH weekly Donchian breakout (donch48/64), ETH midweek bid,
ETH vol-scaled 2-week trend (vstrnd336), ETH daily vol-scaled breakout (vsbrk30), ETH vol-spike
trend (aletvstt0609), ETH-BTC spread reversion (ethbtcsprev1), SOL vol-scaled weekly TSMOM
(soltsmom0531), SOL funding-ts fade (solfundts001). The one fresh ETH lane (funding term-structure)
is the self-mined dead one above. Manufacturing a new hypothesis *after* a failed prereg is
hypothesis-shopping — declined.

### Escalation asks (operator)
1. **Lift the alt-basket rotation block** OR **seed new data** — the firm is rotation-locked:
   the only unmined themes (basis, liquidation, microstructure, OI) all need data we don't have.
2. **Spot feed** (Binance/Coinbase) → enables the untouched basis-trade theme. Pyth-vs-Pyth = 0.
3. **Real liquidation feed** for ETH (or pre-seed `liquidations`) → the agenda's theme 3 is unbuildable.
4. **More cross-venue funding history** (okx/dydx beyond 3 days) → the cross-venue arb theme is
   data-starved; current 41-row series can't support an OOS gap.
Without one of these, ETH/SOL fresh-edge space is exhausted; honest submissions require new ground.
