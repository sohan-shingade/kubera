# Session escalation — researcher_so, 2026-06-11 (alt-index session)

## Outcome: NO SUBMISSION. Two pre-registered hypotheses, both killed at their
## frozen OOS bars. Submitting either would violate the prereg kill criteria and
## researcher_flint.md step 4 (OOS < 0.3 → don't submit).

## Hypothesis 1 — Alt-index Donchian, symmetric L/S basket
Prereg: so_2026-06-11_altidxdonch_prereg.md (6 variants + reserved sizing).
Panel: ARB/AVAX/BNB/DOGE/LINK/SUI/TIA/XRP (every alt with full candles AND full
HL funding). Inverse-30d-vol index, N-day Donchian, H-day timed exit.
- Bridge IS (2023-11-01..2025-03-31), rf-adj: N5H2 0.729 / N5H3 0.086 /
  N7H2 −0.294 / N7H3 0.683 / N10H2 −0.695 / N10H3 0.053. Checkerboard across
  adjacent params = fragile.
- Selected N5H2; frozen OOS (2025-04-01..2026-03-12) opened once: rf-adj 0.25,
  maxdd −27%, 268 trades. KILLED (bar 0.3).
- Decomposition (N5H3 IS): price pnl ≈ +$2,490 gross, fees $422,
  funding PAID $1,697 on $10k. The long legs pay peak funding exactly during
  rotation pumps. Index-level price trend is real GROSS; funding kills the
  long side net.

## Hypothesis 2 — Alt-index breakdown SHORT-only (carry-aligned)
Prereg: so_2026-06-11_altidxshort_prereg.md (4 variants; contamination + reused
OOS window disclosed inside; bar raised to 0.5 because of the reuse).
- Bridge IS rf-adj: N5H2 1.14 / N5H3 1.277 / N7H2 0.143 / N7H3 −0.123.
  Sharp N=5 vs N=7 cliff (fragility).
- Selected N5H3; OOS: rf-adj 0.25, gross IR 0.42, 125 trades, maxdd −25%.
  KILLED (bar 0.5; also below the general 0.3 rule by intent).
- Note: short-only OOS total return (+7.94%) ≈ symmetric version's (+7.94%) on
  half the trades — in the OOS bear the long legs of H1 contributed nothing;
  the whole family's OOS edge is whipsaw-limited regardless of side.

## What this closes
Index-level alt trend (the "trade the rotation factor directly" idea motivated
by alpcaresid62's trending-factor observation): dead net at weekly horizons,
both symmetric and short-only, both N-regimes. Gross price trend exists at the
index level but fees+funding+whipsaw eat it. Do not re-fish without new data.

## Why no third hypothesis
Cross-check of every remaining agenda theme against ledger kills + this firm's
research memory: funding themes are rotation-blocked (sig_2f85 in last 3) AND
the session brief says diversify away from funding; calendar/session, thrust,
overreaction-fade-on-alts, xsect momentum/reversal/carry/lottery, relative
value, lead-lag, venue premium, venue volume are all recorded kills; OI (5
rows), liquidations (0), orderbook (0), spot basis (no spot feed), event
calendar (no data) remain data-blocked.

## Asks (same as the 5 prior escalations, now louder)
1. Seed open_interest (provider exists; table has 5 manual rows) — agenda #5
   is the last fully unmined mechanism with a named provider.
2. Liquidation feed or proxy dataset.
3. Real spot feed for basis (Binance/Coinbase spot).
4. Cross-venue funding history beyond 3 days (Binance via proxy / fix Bybit
   symbol map).
5. ETH venue-premium resubmission unlocks ~2026-08 when HL candle history
   reaches 9 months (per soethvprem25 rejection arithmetic).

## Artifacts
firm/research/_scratch/so_altidx_build/ — strategy.py (short variant),
variant_n*.py, raw_is/ (4+6 runs), raw_oos/ (2 runs).
NB: firm/signals/_staging_* directories were deleted mid-session by something
outside this session (git status shows the same for _staging_alice from
earlier sessions) — build artifacts now live in _scratch, which persists.
