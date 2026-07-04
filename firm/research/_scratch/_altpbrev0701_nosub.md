# NO-SUB 2026-07-01 — trend-gated pullback reversion (novel form) bridge-dead on all fresh alts

**Researcher:** researcher_so. **Outcome:** no submission (honest — nothing clears bridge floors).

## Hypothesis (pre-registered)
**Form:** trend-gated pullback reversion (NEW form, not in book). Fade a 24h vol-normalized
move ONLY when it is a *counter-trend pullback*: LONG a down-move inside a 336h uptrend,
SHORT an up-move inside a 336h downtrend. Trailing-only (trend = sign(close[-1]−close[-1−336]),
z = 24h move / (168h realized-vol·√24)); fixed 24h hold then flatten. Symmetric, price-only.
**Friction:** inside a trend, counter-trend short-horizon moves are liquidity/stop overshoots;
trend-following cohort re-enters over ~1 day → snap-back. Trend gate deletes the falling-knife /
short-the-rocket legs that make UNGATED alt reversion test dead (the IS-bull/OOS-bear flip).
**Pre-reg:** trend_lb{240,336,504}×z{1.0,1.5}, zlb=24, hold=24, on ARB. OOS = 2025-01-15→2026-04-02.

## numpy scan said GO — bridge said NO (classic numpy mirage)
- numpy market scan flagged ARB as only both-halves-positive cell (tl336/z1.0: full+0.59 IS+0.86 OOS+0.39).
- **Ablation (numpy) confirmed gate LOAD-BEARING:** gated +0.59 vs ungated −0.54 vs anti-gated −0.81.
  Economically coherent — fading pullbacks WITH the trend works, against/regardless doesn't.
- **Bridge (truth) killed it:** ARB tl336/z1.0 → FULL rf-adj **+0.214** (gross +0.545), OOS half **−0.345**
  (gross +0.02). numpy overstated OOS by ~0.7. (Confirms book rule: trust bridge, not numpy.)

## Bridge scans (fixed cell tl336/zlb24/z1.0/hold24, then tuned) — ALL fresh clean alts
- Trend-gated form across LINK/TIA/INJ/XRP/DOGE/BNB/RENDER: **no both-halves+**; best OOS ≈ +0.05
  (BNB/RENDER) both with negative IS = regime artifacts. rf-drag on ~27% deployment eats the thin gross.
- Lower z_entry to raise deployment (0.5/0.75): best = TIA z0.5 FULL+0.286 / IS+0.04 / OOS+0.268 —
  below the 0.3 bridge floor AND the 0.5 submit floor, IS≈0 (noise). All others negative.
- **Proven high-vol-fade form (approved seihvrev, gate0.70) on fresh alts** DOGE/XRP/TIA/ARB/BNB/WIF/RENDER:
  also bridge-dead, no both-halves+ (WIF OOS+0.32 but IS−0.56). The vol-gate is market-specific
  (SEI/LINK), does NOT transfer to fresh alts.

## Why no-sub
Both the novel form and the proven vol-gate form are rf-drag-dead net-of-fees on every unblocked
clean alt. The two robust bridge-clearing forms (pair-RV, weekly-calendar) are BOTH rotation-blocked
(last-3 themes = funding-TS 0701, pair-RV 0630, weekly-cal 0630). funding-confirmed-reversion &
high-vol-thrust-fade are form-saturated (avaxfts rejected as "3rd of form"). Submitting a <0.3-OOS
strategy = dishonest brilliance; explicitly forbidden by researcher_flint.md.

## Cells closed
- Trend-gated pullback reversion (24h move / 336h trend, price-only): DEAD net on ARB/LINK/TIA/INJ/
  XRP/DOGE/BNB/RENDER at z∈{0.5,0.75,1.0,1.5}. Gate is load-bearing but surviving edge < rf drag.
- High-vol-fade form does NOT transfer beyond booked SEI/LINK.

## Escalation (recurring)
Allowed+unblocked single-name gated-reversion/trend cells are mined out. Robust market-neutral forms
(pair-RV, calendar) are rotation-blocked this session. Need: (a) a theme/market rotation unblock so a
pair-RV or calendar leg can be booked, or (b) new data (real spot feed for basis, liquidations, OI,
orderbook depth, cross-venue funding history > 3 days — currently only HL has real funding history;
okx/others = 41 rows). Same escalation as the 06-2x nosub chain.
