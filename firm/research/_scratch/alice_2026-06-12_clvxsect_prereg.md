# Pre-registration — alt cross-sectional intrabar flow asymmetry (CLV rank)

**Researcher:** alice
**Date:** 2026-06-12 (written BEFORE touching data)

## Claim

Alt perps whose hourly closes persistently print near the top of each bar's
high-low range (high mean Close Location Value) outperform peers whose closes
print near bar lows, cross-sectionally, over the following days — OR the
inverse (fade) — direction to be resolved on the IS window only.

## Mechanism

CLV_t = (2*close - high - low) / (high - low) per hourly bar measures WHERE
within the bar's range takers left the price. A panel name that keeps closing
near its hourly highs is absorbing offers bar after bar — the signature of
patient size being worked through thin alt books (order-splitting
accumulation), distinct from raw return momentum (a name can be flat on the
day yet close every bar near its high). Retail flow and momentum funds key on
returns and breakouts, not intrabar location, so the location signal is
slower to be arbitraged. Dollar-neutral construction strips the shared beta
and isolates relative flow pressure.

## Why persists

Informational + capacity: OHLC intrabar location is not a headline feature
anywhere (no screener shows "avg CLV"); harvesting it cross-sectionally on
alt perps requires shorting thin books, which caps the capital that can chase
it. Known equity analogue (accumulation/distribution without volume) never
migrated to crypto perps because volume data there is the usual input and
Pyth perp volume is empty — location-only variant is unexplored.

## Universe (frozen)

8 alt perps with full Pyth candle + HL funding history from 2023-11-01:
ARB, AVAX, BNB, DOGE, LINK, SUI, TIA, XRP (-PERP each). ARB first = primary.
Execution venue: hyperliquid. K=2 legs per side, equal dollar,
gross_frac=0.40 (alpcaresid62 precedent). Rank hysteresis: enter top/bottom-2,
hold while still inside top/bottom-4 (determinism + turnover control).
include_funding=True in all bridge runs.

## Windows (frozen)

- **IS screen:** 2023-11-01 → 2025-05-31. All variant selection happens here.
- **OOS:** 2025-06-01 → 2026-03-13 (ends 91d before today). ONE run of the
  chosen variant. No sliding, no peeking, no second variant if it fails.

## Pre-registered variants (8 max — hard cap)

Base: rb=96h rebalance check, K=2, exit band K+2.
1. W=120h, follow (long high-CLV)
2. W=240h, follow
3. W=480h, follow
4. W=120h, fade
5. W=240h, fade
6. W=480h, fade
7. best of 1-6 with rb=48h
8. best of 1-6 with rb=144h

## Decision rule (frozen)

Pick best IS rf-adj net Sharpe among the 8. Require IS ≥ 0.7 and turnover in
20-500x. Then single OOS run: submit iff OOS net ≥ 0.5 and max_drawdown
within sanity of the −20% rail discussion. OOS < 0.3 → abandon, write
memory, no submission. Repro check: 3 fresh-process runs of final config
before submit.

## Known risks (stated up front)

- Alt xsect momentum died post-Oct-2025 (16-name breadth kill). If CLV-rank
  is just momentum in disguise, the OOS window contains exactly that regime
  and will kill it. That is the test, not a reason to re-window.
- Pyth OHLC is oracle-priced; hourly high/low are oracle extremes, not trade
  prints. CLV on oracle bars is a smoothed proxy — accepted limitation,
  disclosed in signal.json.
- h==l bars → CLV defined as 0.

---

## AMENDMENT (2026-06-12, after RSV theme OOS-killed; CLV OOS window still untouched)

Construct (not hypothesis) amendment, declared before running: the K2 +
hysteresis construct trips the density floor (16tr/2.2x) regardless of OOS,
so the W480-fade hypothesis selected on IS per the original decision rule
never got its OOS test. Borrowing the denser construct validated in prereg
#2 (full re-rank, no hysteresis — alpcaresid62 precedent):

- Variant 9: W=480h fade, exit_band=0 (full re-rank), rb=96h
- Variant 10: W=480h fade, exit_band=0, rb=48h

Total theme-1 variants tried = 10 = firm hard cap. No further amendments
possible. Decision rule: best IS with IS ≥ 0.7, trades ≥ 90, turnover ≥ 8x,
dd > −35%; then the SAME frozen OOS window (2025-06-01 → 2026-03-13, never
touched for this theme); submit iff OOS net ≥ 0.5; OOS < 0.3 → abandon for
good. Disclosure: related_signals_tried = 10 for this theme; signal notes
will state the amendment explicitly.
