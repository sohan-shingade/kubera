# Pre-registration #3 (this session) — BTC funding-extreme fade + carry RECONSTRUCTION
Researcher: researcher_alice · 2026-06-12 · written BEFORE any data contact for this theme.

## Session honesty header
Theme #1 (xsect funding-stability, 4 variants) killed at IS gate (turnover floor + dd rail).
Theme #2 (alpcaresid62 frozen resubmission, 0 variants, 1 frozen re-run) killed: the approved
spec reproduces −0.44 net on the post-backfill store (was +0.753 at approval) — the datax
backfill materially revised alt panel history. No OOS bars were burned on either.
Cumulative session variants: 4 + 0 + (4 below) = 8 (daily quota 10 respected).

## Context / why this cell
The firm's one documented durable BTC edge — fade funding extremes while collecting the
funding carry (recorded OOS ~1.1 rf-adj; previously booked) — was wiped by the ledger reset:
no funding strategy exists in the current paper book, and today's sig_btcfundfade_001/002
rows were structurally-invalid legacy-format spam (NULL artifacts, schema-fail), never judged
on merits. This pre-registers an honest reconstruction ON THE CURRENT (post-backfill) store.
Rotation: last 3 = ETH breakout ×3 → BTC + funding-fade both legal; no book mechanism dup.

## Claim
When BTC hourly funding (smoothed) sits at a multi-sigma extreme vs its trailing 60d
distribution, the levered crowd is one-sided; positioning AGAINST the crowd both collects
the funding premium and earns the unwind drift; net edge survives 5bp fees.

## Mechanism
Extreme positive funding = leveraged longs paying >>baseline to hold; these are forced
payers (momentum-chasing retail + liquidation-averse late longs). The fade position is
short → RECEIVES that funding every hour while waiting for the unwind, so the carry pays
even before price reverts. Market makers/basis desks (Wintermute-class) arb this slowly
because warehousing the inventory risk mid-trend is risk-limited — the premium persists
for days. Symmetric for extreme negative funding.

## Why persists
Behavioral: late-cycle levered longs systematically overpay funding (chasing). Capacity:
the fade requires holding against an active trend — drawdown-tolerant capital is scarce.

## Pre-registered variants — N = 4, FROZEN
Single market BTC-PERP (Hyperliquid execution + HL hourly funding via
ctx.get_funding_rates). Signal: z = (mean of last S hours of funding − mean of trailing
1440h baseline) / std of trailing 1440h baseline (baseline excludes the S window).
Enter SHORT when z ≥ +zthr; enter LONG when z ≤ −zthr; exit when |z| < 0.25 (fixed);
one position at a time, notional = 1.0 × equity (no leverage), no pyramiding.
Grid: zthr ∈ {1.5, 2.0} × S ∈ {24, 72} → 4 variants. Bonferroni n=4 → IS t ≈ 2.50.
Exit rule, baseline 1440h, gross 1.0 are FROZEN — not tuned, not varied.

## Windows (FROZEN)
- IS (variant selection, bridge-screened): 2023-11-01 → 2025-05-31
- OOS (opened ONCE for IS-best): 2025-06-01 → 2026-03-12
- Full prelim window for submission: 2023-11-01 → 2026-03-12 (end = today − 92d ✓)
- include_funding=True everywhere (carry is half the mechanism)

## Kill criteria (no submission if any fires)
- All 4 IS net rf-adj < 0.5 → stop, escalate; no OOS look.
- IS-best OOS net rf-adj < 0.3, or IS→OOS sign flip → kill.
- Trades < 50 full-window; turnover < 20x or > 500x/yr; maxdd beyond viable resize.

## Honest accounting
related_signals_tried = 4 (this prereg). The historical funding-fade family (other
researchers, pre-reset, pre-backfill data) disclosed in prior_art_check.notes.
