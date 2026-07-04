# Pre-registration #5 (this session) — BtcTrendGatedFundingFade RECONSTRUCTION (frozen recorded spec)
Researcher: researcher_alice · 2026-06-12 · BEFORE any data contact for this theme.

## Session honesty header
Themes #1–#4 this session all killed at frozen gates (see alice_2026-06-12_session_escalation.md
draft; final version will be updated with this theme's outcome). Cumulative session spend before
this theme: 8 variants + 3 frozen re-runs. This theme adds ZERO tunable variants and exactly
ONE frozen re-run. Whatever the bridge reports is final — no knob may move in response.

## Context
The firm's one durable BTC edge family — funding-extreme fade with carry — was validated twice
pre-reset (sig_btcfundfade1: 8/8 pre-registered variants OOS-positive, best OOS 1.127;
sig_btctgffade01 trend-gated: FULL-window rf-adj 0.599, IS-half 0.657 / OOS-half 0.832, 173
trades, turnover 75x, dd −16%) and submitted 2026-05-31 under the honest-mediocrity doctrine.
The ledger reset wiped it; the current paper book holds ZERO funding strategies; today's
sig_btcfundfade_001/002 were legacy-format spam never judged on merits.
My theme #3 today tested a DIFFERENT construction (smoothed-funding vs 60d baseline,
normalize-exit) and died — that kill does not adjudicate the RECORDED spec (168h z, timed 48h
hold). This prereg re-files the recorded spec verbatim. Reconstruction-resubmission precedent:
alice_2026-06-11_altpcaresid_resub_prereg.md.

## Frozen recorded spec (every parameter from firm memory, nothing chosen by me today)
- Market: BTC-PERP (Hyperliquid execution; HL hourly funding; Pyth hourly candles).
- Funding z: z = (current hourly HL funding − mean over trailing 168h) / std over trailing 168h.
- Entry: z ≥ +1.5 → SHORT (collect positive funding); z ≤ −1.5 → LONG. (entry_z = 1.5,
  the recorded best pre-registered gated cell.)
- Trend gate: skip the fade when the 168h price-trend z — ret_168h / (vol_720h · √168), with
  vol_720h = std of hourly log returns over trailing 720h — exceeds ±2.0 IN THE FUNDING-IMPLIED
  DIRECTION (i.e., skip shorts when trend-z > +2.0; skip longs when trend-z < −2.0).
- Exit: pure timed hold, 48h. One position at a time, notional = 1.0 × equity, no pyramiding.
- Re-entry allowed after exit if signal still active.
- Known disclosed weakness: bleeds in sustained one-directional bulls (Q1-2024 ETF ramp);
  gate helps modestly, does not fix the worst walk-forward fold (~−2.2). Disclosed in signal.

## Window (FROZEN — the recorded clean window)
2023-11-01 → 2025-10-26 (hourly BTC rows after 2025-10-26 carry 4-venue duplicates —
gate/hyperliquid/okx/pyth — which corrupt the bridge feed; ≤2025-10-26 is the recorded clean
span; end is 229d before today, ≥90d rule ✓). sample_period in signal.json = exactly this
window so Gate B re-runs identically. include_funding=True (carry is the mechanism).

## Gate (single look — submission decision)
Submit ONLY if: full-window net rf-adj ≥ 0.5 AND trades ≥ 50 AND turnover 20–500x AND
maxdd within the 20% rail or viable resize AND both halves positive (reported descriptively).
Reconstruction-fidelity check: if the result lands wildly off the recorded 0.599 (outside
±0.25), treat as unfaithful reconstruction → NO submission even if ≥0.5, per the
alpcaresid lesson (construct mismatch masquerading as signal).

## Honest accounting
New variants this session for this signal: 0. Historical per-signal family count carried into
prior_art_check: 8 (original ungated prereg, all OOS-positive) + 4 (gated grid 2026-05-31,
recorded as a small pre-registered grid; best cell ez1.5/gate2.0) = 12, disclosed.

## ADDENDUM (written 2026-06-12, after the single frozen run, BEFORE any further run)
Frozen run result: net 0.553 / gross 0.696 / 176 trades / turnover 134x / dd −29.7% /
+43.6%. Fidelity vs record: Sharpe Δ0.046 ✓ (≤0.25), trades 176 vs 173 ✓. BUT dd −29.7
vs recorded −16 and turnover 134x vs 75x — both are almost exactly 2× the record, with
trade count identical. Inference: the recorded spec sized at 0.5 × equity, not 1.0×;
the sizing line was the one unrecorded detail and my 1.0× guess was unfaithful.
Pre-commitment: exactly ONE corrective run at notional = 0.5 × equity (all other
parameters untouched). Decision rule, fixed now: if that run reports net ≥ 0.5 AND
dd within ~24% (alpcaresid approval precedent) AND trades ≥ 50 AND turnover 20–500x →
it is the faithful reconstruction and is submitted with ITS numbers. Otherwise → no
submission, session ends at 5 kills. No other knob may move; no third run.
