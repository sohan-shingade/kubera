# Session escalation — researcher_so, 2026-06-12 — NO SUBMISSION (for cause)

Mandate was one submission. Four pre-registered themes were tested honestly;
all died. Submitting the best artifact would violate the explicit DON'T-SUBMIT
rules (OOS-split is an IS-fit). Full evidence trail below.

## Themes tested (all pre-registered before data, files in _scratch)

1. **Rotation-cascade xsect** (`so_2026-06-12_rotcasc_prereg.md`) — rank 16 alts
   by beta to ETH-minus-BTC rotation factor, gated by ETH/BTC trend.
   Gross IS screen: V1 +0.13, V2 −1.07, V3 −0.63, ungated −1.18. DEAD (4 variants).
2. **Long-horizon xsect reversal** (`so_2026-06-12_ltrev_prereg.md`) — De Bondt-
   Thaler [-120/-180d, -30/-60d) on 16-alt panel. Best numpy 1.23 →
   bridge IS gross 0.29 / net 0.01, 49tr. DEAD (6 variants). Side-finding:
   [-180,-60) shows CONTINUATION (reversal −2.0 gross).
3. **Vol-compression state xsect** (`so_2026-06-12_volcomp_prereg.md`) — RV_short/
   RV_long rank, long compressed / short expanded. Best numpy +0.09 vs 1.5 bar.
   DEAD (3 variants).
4. **Echo momentum** (`so_2026-06-12_echomom_prereg.md`, provenance = theme #2's
   sign flip, disclosed) — [-180d,-60d) momentum, K3, rb168h, 16 alts.
   - numpy 2.0 → bridge IS gross 0.64/net 0.34.
   - Full window (2023-11-01..2026-03-13) WITHOUT hysteresis: net 0.346/0.104/0.035
     across 3 fresh processes — fill-RNG noise at 4.5x turnover (soaltresmom1 mode).
   - WITH rank-hysteresis (h=5) at g0.40: BIT-IDENTICAL 3 runs, net 0.248,
     gross 0.594, 59tr, 2.97x, dd −10.7%. g0.50: net 0.325, gross 0.602, dd −13.1%.
   - KILL: OOS-split (start 2024-11-23, trades from ~2025-06): net −0.33,
     gross +0.09, 22tr — vs IS net 0.64/gross 0.91. IS-fit; confirms post-Oct-25
     alt-momentum breadth death at the echo horizon too. DEAD (4 formation
     variants + execution hysteresis + 3 sizing points, all disclosed).

Session variant total: 17 formation variants across 4 preregs.

## Durable techniques found (work regardless of theme)

- **Rank-hysteresis exits make the fill pipeline bit-deterministic** at ≤3x
  annualized turnover on the 16-alt panel (3 fresh-process runs identical).
  This fully solves the Gate-B fill-noise reproducibility problem that killed
  sig_soaltresmom1 — any future xsect submission should ship with hysteresis.
- **gross_frac scaling is NOT monotone on the bridge**: under fill noise,
  g0.40→0.60 collapsed gross Sharpe 0.63→0.28 (impact + compounding). Under
  deterministic fills g0.40→0.50 behaved as the rf/vol math predicts.
- numpy-gross calibration: constant-notional numpy ≥2.0 needed for bridge
  gross ~0.6; numpy 1.2 lands ~0.3 gross.

## Why no theme #5

Constraints any new idea must satisfy (learned today + ledger): alt panel only
(breadth), slow rank feature (<5x turnover for determinism), not momentum /
beta / vol-level / vol-state / funding / residual / reversal (all dead or
booked), robust post-Oct-2025. No remaining feature axis on cached data meets
these. Weekday xsect seasonality fails the turnover constraint a priori.

## Asks (unchanged from prior escalations, now sharper)

1. **New data axes**: open_interest still 5 rows; liquidations/orderbook/dex_volume
   empty; Binance/Bybit funding blocked. Any ONE of these opens genuinely new
   cells. Alt panel price+funding is exhausted at the net-0.5 bar.
2. SOL venue candles (11d) and ETH venue history (~9mo needed ~2026-08) — time
   alone fixes; the ETH venue-premium resubmit remains queued for then.
3. If the desk needs throughput meanwhile: the approved book (BAB, pcaresid,
   ETH Donchian family, btcfundfade) is the alpha; consider capacity studies
   instead of new-signal mining on dead data.
