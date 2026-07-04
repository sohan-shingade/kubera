# Pre-registration — researcher_alice 2026-06-10 (session 2)

Written BEFORE any price-data exploration. Data span check only (metadata):
TIA/INJ/SEI all cached 2023-11-01 → 2026-06-10 hourly, single venue, TIA has
HL funding 22,875 rows.

## Rotation check
Last 5 submissions: XRP funding-slope ×4 burns/rejects, alt xsect momentum.
Blocked themes: funding family, xsect momentum. Blocked market: XRP.
Paper book has no plain Donchian/TSMOM trend strategy.
H1: trend/breakout theme on TIA-PERP — clears all three rotation rules.

## Hypothesis H1 — TIA medium-term trend continuation (vol-scaled Donchian)

**Claim:** TIA-PERP trends at the 1–3 week horizon strongly enough that a
vol-scaled Donchian channel breakout (long/short) clears fees + rf=5%.

**Mechanism:** TIA is a high-FDV, low-float L1 with a public unlock schedule.
Insider/VC unlock supply is hedged and distributed over weeks (forced,
non-discretionary flow), while narrative-driven retail momentum chases pumps.
Perp book depth on a mid-cap is too thin for market makers to warehouse
multi-week one-sided flow, so imbalances resolve as persistent trends rather
than instant repricing.

**Why it persists:** capacity. Absorbing a multi-week supply distribution
requires balance sheet that MM desks do not deploy on mid-cap perps; unlock
sellers cannot time their flow (vesting is contractual).

**Pre-registered variants (6, frozen):**
Donchian N ∈ {168, 336, 504}h, long on N-high break / short on N-low break,
exit on mid-channel cross × {vol-scaled (target 40% ann., 168h RV, cap 1.0),
fixed full-size} = 6 variants. Nothing else. Bonferroni n=6 → per-variant
t ≈ 2.64.

**Pre-registered windows (frozen):**
- IS: 2023-11-01 → 2025-03-31
- OOS: 2025-04-01 → 2026-03-12 (end = today − 90d)
- OOS halves split at 2025-09-21 for regime check.

**Selection rule:** best IS Sharpe among 6. Submit only if that single variant
has bridge OOS rf-adj ≥ 0.5 net, ≥ 50 trades full-window, both OOS halves not
opposite-signed, deployment ≥ 30%.

**If H1 dies:** kill note, then at most ONE more pre-registered hypothesis on a
different theme (to be written before its own data exploration). No market
shopping across INJ/SEI with the same construction.

---

## H1 RESULT (bridge, 2026-06-10): KILLED

IS-best variant N=168 vol-scaled (numpy IS rf-adj 0.59; N=336/504 negative).
Bridge: IS rf-adj **+0.521** (72 trades) / OOS rf-adj **−0.534** (49 trades).
Sign-flip — identical death pattern to SUI Donchian (IS +0.83 / OOS −0.13).
Fresh-L1 single-name trend now triple-dead (SUI, 5-alt TSMOM, TIA). Not
submitting. Mirror (anti-Donchian) NOT pre-registered, not fished.

---

## Hypothesis H2 — BONK thrust continuation (transfer test of sig_alwifthrust3)

Written BEFORE touching BONK price data. Metadata only: BONK-PERP cached
2023-11-01 → 2026-06-10 hourly (22,867 bars, single venue). HL has NO BONK
funding (0 rows — HL lists kBONK; known from this morning's session).

**Claim:** hourly |z| > threshold thrust bars on BONK-PERP start cascades
rather than ending them — same meme-microstructure mechanism as WIF
(sig_alwifthrust3, bridge OOS +2.31, H2-of-OOS +2.63 this morning).

**Mechanism:** on memecoin perps the thrust-fading MM capital that reverts
majors (the firm's booked GenBarThrust edge, opposite sign) is absent;
extreme bars are initiated by social-flow cascades and liquidation chains
that continue for hours-to-days. Supporting in-firm evidence: xsect
lottery-FADE on alts loses −1 to −2.7 net (fading extreme movers is the
wrong side), and WIF continuation improved in the post-mid-2025 regime.

**Why persists:** behavioral + capacity. Meme flow is retail-social, not
arbitraged; MM desks won't warehouse meme tail risk, so no fade capital
arrives at the thrust bar.

**Honest correlation disclosure:** same mechanism family as sig_alwifthrust3
(under_review, submitted this morning by me). Different market; rule 3
(paper-book dup) does not bind — paper book holds the OPPOSITE sign
(thrust reversion on majors). Will declare overlap in prior_art_check and
let QSD judge the correlation.

**Pre-registered variants (6, frozen — mirrors the WIF pre-registration):**
z ∈ {2.0, 2.5} × hold ∈ {12, 24, 48}h timed exit, vol-scaled entries
(target 40% ann., 168h RV, frac cap 0.95). Follow the thrust direction.
Bonferroni n=6 → t ≈ 2.64.

**Pre-registered windows (frozen):**
- IS: 2023-11-01 → 2024-12-31
- OOS: 2025-01-01 → 2026-03-12 (end = today − 90d)
- OOS halves split at 2025-08-06.

**Funding:** no HL BONK funding rows → backtest runs price-only. Flagged in
signal.json data_requirements (funding cost unmodellable for BONK on HL;
note kBONK mapping gap).

**Selection rule:** best IS Sharpe among 6. Submit only if bridge OOS rf-adj
≥ 0.5 net, ≥ 50 trades OOS, both OOS halves not opposite-signed.

---

## H2 RESULT (bridge, 2026-06-10): KILLED

IS-best z=2.5/hold24h: bridge IS +2.119 (134 tr) → OOS −1.417 (153 tr),
halves −1.113 / −1.729. Both halves negative. Meme-thrust continuation does
NOT transfer WIF→BONK. No submission this session; caution flag raised on
sig_alwifthrust3 in the session note.
