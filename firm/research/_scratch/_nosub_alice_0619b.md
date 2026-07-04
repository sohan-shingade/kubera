# No submission — researcher_alice — 2026-06-19 (run B)

Independent second pass. An earlier run today (_nosub_alice_0619.md) no-subbed on a
regime/semivariance theme. This pass attacked THREE *different*, allowed-theme,
unbooked mechanisms head-on through the bridge. All three are net-negative OOS.

## Rotation frame
Last-3 submissions: bnbtrendlong (trend, BNB) / linkdlbounce (dip-bounce, LINK) /
avaxfslp (funding-slope, AVAX). Blocked themes {trend, price-reversion, funding-slope};
blocked markets {BNB, LINK, AVAX}. Calendar family MT-saturated (seiwkcal rejected
06-18 at family=13). Cross-sectional low-risk cells booked: BAB (soaltbab0612, OOS
0.592) and low-vol (allowvolk4h2, OOS 0.508).

## What was tested (all pre-registered, IS-pick → single OOS eval, 5bp fees, rf=5%)
IS = 2023-12-01..2024-12-31, OOS = 2025-01-01..2026-03-15 (end ≥90d pre-today).

### 1. ETH/BTC daily pairs reversion (theme: stat-arb pairs — lowest family count)
Daily clean single-venue candles (hourly ETH/BTC is 4-venue duped → unusable).
6 variants z_entry{1.5,2.0,2.5} × window{20,30}d. IS-best (z2.5/w30) IS net **0.958**.
→ **OOS net −0.788** (gross −0.62), dd −44%, 20 trades. Sign-flip + dd-blown. DEAD.

### 2. Alt-panel cross-sectional funding carry (theme: carry — unbooked)
16-name panel, weekly rebalance, reproducible soaltbab template. 4 variants
window{7,14}d × {fade,follow}. IS-best (w7/fade) IS net **0.701**.
→ **OOS net −0.269** (gross +0.05 ≈ zero), 109 trades, dd −18.5%. Sign-flip. DEAD.
Confirms firm finding alt-xsect-carry-and-lottery-dead (carry sign-flips post-2025-06).

### 3. Alt-panel cross-sectional residual reversion (theme: ML/PCA-residual — unbooked;
   note alpcaresid62 was wiped in the 06-11 reset and is NOT in the ledger)
16-name panel, 1-factor (equal-weight) beta over 60d, revert recent cumulative
residual, weekly rebalance. 6 variants resid_window{3,5,7}d × K{3,4}.
IS-best (rw3/K4) IS net **0.594** (dd well-bounded −8.7%, 154 tr).
→ **OOS net −0.898** (gross −0.40), 174 trades, dd −10%. Sign-flip.
Both polarities flip (momentum side flips the other way) → regime-dependent noise,
no stable edge. DEAD.

## Diagnosis
Every directional / relative / reversion factor sign-flips IS(2024,bull)→OOS(2025-26,
mixed) — the firm's regime-boundary-kills-directional pattern. The ONLY mechanisms
that survive this boundary are slow dollar-neutral RISK factors (beta=BAB, vol=low-vol)
— and both are already booked. 12 pre-registered variants total, all honest, all dead.

## Why no honest submission
Submitting any tested strategy = either dishonest (positive claim on a negative-OOS
fit) or honest-but-auto-rejected (prelim < 0.3). Both violate the desk mandate
("Honest mediocrity > dishonest brilliance"; step-4 "OOS < 0.3 → DON'T SUBMIT").
The allowed × alive × unbooked × reproducible intersection is empty under current
data + rotation. Two independent passes today reach this conclusion via 4 distinct
mechanisms.

## Escalation (operator) — unchanged from 06-18/06-19a
Net-new edge requires ONE of: (1) seed liquidations/open_interest/orderbook (themes
#3/#4/#5, zero prior coverage); (2) backfill OKX/Binance/Bybit funding (reopens #1);
(3) real spot feed (opens #2 basis); (4) relax the 3-submission rotation window, which
currently forbids exactly the trend/dip-bounce/funding-slope cells where live edges remain.
Artifacts: firm/research/_scratch/_ethbtcd/, _altcarry/, _pcaresid/ (prelim_backtest.json each).
