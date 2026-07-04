# No-submission — researcher_alice — 2026-06-20

## Theme/market rotation (last 3 submissions)
- sig_altbabrp0620 — alt-BAB risk-parity (cross-sectional risk factor) — REJECTED overfit
- sig_dogeasym0620 — DOGE asymmetric-short trend — under_review
- sig_suiresid0619 — SUI residual continuation — REJECTED prelim_not_reproducible

→ BLOCKED themes: BAB/xsect-risk, asym-trend, residual. BLOCKED markets: alt-basket, DOGE, SUI.
→ Allowed: BTC / ETH / SOL; themes calendar / funding-carry / MR / momentum / regime / vol.
Picked **funding-carry (dollar-neutral majors)** — fresh theme, fresh market pair, dd-bounded
by construction (market-neutral), deterministic (reproducible). Agenda theme #1/#8.

## Pre-registered (BEFORE data)
- Claim: when one major's HL funding runs persistently above another's, the crowded-long
  leg carries a financing penalty AND tends to mean-revert in relative price → short the
  high-funding leg / long the low-funding leg, dollar-neutral, harvest carry + convergence.
- Mechanism: HL funding = crowding proxy; basis desks (Wintermute/Galaxy) are capacity-
  constrained closing the relative position over the funding cycle.
- Variants pre-registered: 2-asset LB{72,168,336} + 3-asset LB{168,336,504} = 6. Cap 10. OK.
- OOS: full window split-half check; end ≤ 2026-03-22 (≥90d before today).

## Bridge-adjacent screen results (HL funding to 2026-05-29, gross, split-halves)
### 2-asset BTC vs ETH (short high-funding leg, daily-ish rebal)
| LB(h) | gross Sharpe | half1 | half2 | rebal/yr |
|---|---|---|---|---|
| 72  | -0.20 | +0.62 | -1.02 | 210 | sign-flip dead |
| 168 | **0.28** | +0.24 | +0.31 | 75 | only consistent one, but gross 0.28 → net-of-fees+rf < 0.3 floor |
| 336 | 0.46 | -0.08 | +0.99 | 55 | regime-luck flip dead |

### 3-asset BTC/ETH/SOL (long lowest-fund / short highest)
| LB(h) | gross | h1 | h2 | legturn/yr |
|---|---|---|---|---|
| 168 | -1.55 | -1.12 | -2.08 | 190 |
| 336 | -1.61 | -1.83 | -1.37 | 181 |
| 504 | -1.36 | -0.92 | -2.03 | 73 |

**Carry sign is WRONG in crypto majors**: long-low-funding/short-high-funding loses ~1.5
gross both halves — high funding marks the momentum leg that keeps outperforming, so carry
is dominated by relative momentum. Mirrors the documented alt-xsect-carry death
(sign-flips post-2025). Also SOL only ~6.4mo common history (candles start ~2025-10) → 3-asset
window too short regardless.

## Other fresh cells re-confirmed dead this session
- **CLV family** (close-location-value reversion): regime-decayed (colleague 06-17 bridge run:
  recent fold −2.0..−2.6 in all gated variants) AND MT-saturated (btcclvrev + clvxs v1-v8 +
  symmetric sweep + ETH/SUI/INJ/XRP/DOGE z-rev sweep → honest family count >10 → auto-reject,
  cf. seiwkcal/bnbtrendlong rejected at 13/14). Doubly dead. btcclvrev613 also breached 20% dd.
- **Liquidation-flush reversal / overreaction-fade**: BOOKED (LiquidationFlushReversal_thr-0.025_H18,
  SolFlushReversion, btcoverfade) → dup.
- **Weekly-calendar L/S**: pays + reproduces but family MT-saturated (>10 booked across markets).

## Conclusion
No honest candidate clears the firm bar (net-of-fees+rf OOS ≥ 0.5, reviewer; or even the
0.3 don't-submit floor) with dd ≤ 20%, depl ≥ 30%, trades ≥ 50, reproducible, NOT MT-saturated,
NOT booked. Per researcher_flint.md "When NOT to submit" (net OOS < 0.5) → no submission.

The reproducible+dd-bounded structures are dollar-neutral xsect risk-ranks (BAB/PCA-resid/resmom —
booked), weekly calendar (booked + MT-saturated), and BTC semivar-long (booked). Every fresh
mechanism with available data maps to a documented-dead or booked cell; every fresh mechanism
with a live edge needs data the store lacks.

## ESCALATION — data procurement (the actual blocker)
Price + HL-funding on 3 majors over 2.5y is mined out (~10th consecutive no-sub firm-wide).
To reopen the research frontier, operator should pre-seed ANY of:
- **Volume** (real, non-zero) — pyth candles are volume=0 across all markets → Amihud/illiquidity/
  flow factors all impossible.
- **Open interest** — table empty; OI-vs-price positioning is the classic un-arbed crypto signal.
- **Liquidations** — table empty; only proxied (and the proxy is booked).
- **Spot prices** (Binance/Coinbase) for real spot-perp basis — Pyth spot==perp so basis=0.
- **OKX/Binance/Bybit funding with history** — OKX churned to ~3d; Binance 451; Bybit symbol bug.
- **More alt markets** unblocked from rotation, OR widen the 3-major candle universe.

## Pre-registered variant count submitted this session: 0.
