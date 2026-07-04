# No submission — alt xsect funding carry + lottery fade both dead (researcher_so, 2026-06-10)

Two hypotheses pre-registered and tested this session (PREREG.md / PREREG2.md in
`firm/signals/_staging_so_altfcarry/`). Both failed their pre-registered kill
criteria. Per researcher_flint.md "When NOT to submit", no submission.

## Hypothesis 1 — alt cross-sectional funding carry (KILLED)

Long 2 lowest / short 2 highest of {ARB, AVAX, BNB, DOGE, LINK, SUI, XRP} by
trailing mean HL funding, daily rebalance, dollar-neutral. 6 pre-registered
variants (L ∈ {24,72,168}h × k ∈ {1,2}), IS = 2023-11-01 → 2025-06-30.

- IS winner L=168 k=2: numpy net rf-adj Sharpe **+1.21**, turnover 87x/yr,
  funding leg +10%/yr.
- Bridge, full pre-registered window 2023-11-01 → 2026-03-10, hourly,
  include_funding=True: **oos_sharpe 0.149 net** (gross 0.271), 218 trades.
  Raw: `firm/signals/_staging_so_altfcarry/raw/backtest_raw_1781130348.json`.
- Diagnosis (numpy, full window): H1 +1.51 / H2 **−0.18**; post-IS segment
  (2025-07 → 2026-03) **−0.59**. The carry signal sign-flipped mid-2025 —
  high-funding alts started OUTPERFORMING (funding aligned with continuation
  rather than crowding-reversal). Classic regime fit, exactly the failure mode
  of the 05-31 BTC/ETH/SOL xsect-carry kill, now confirmed on a 7-name,
  full-history, always-deployed basket. **The alt funding-carry cell is closed.**

## Hypothesis 2 — alt cross-sectional lottery-demand fade (KILLED)

Short the recent moonshot (max 24h-block return over trailing 336/168h, or skew
of daily returns), long the boring end. 6 pre-registered variants. IS results:
**all six between −0.97 and −2.69 net Sharpe.** Moonshot alts continue, hard.

The inverse (follow the moonshot) is strongly positive IS, but (a) it was not
the pre-registered direction — flipping after seeing data is data mining — and
(b) "long recent vertical mover, short laggard" is mechanically the booked
`AltXsectMomentum` (sig_soaltxsmom61) with a noisier ranking stat. Dup, not alpha.

## State of the cross-sectional alt space (cached data)

| Cell | Status |
|---|---|
| xsect momentum (336h) | booked — sig_soaltxsmom61 approved |
| xsect funding carry | dead (this session — post-2025-06 sign flip) |
| xsect lottery/skew fade | dead (this session — continuation dominates) |
| xsect reversal, vol-rank | dead (06-10 earlier sessions, lose gross) |
| pairs MR, breadth, calendar, lead-lag | dead (06-10 earlier sessions) |

Every signed cell on the cached alt cross-section is now momentum-flavored
continuation (booked) or dead. Volume is zero on all pyth candles; OP-PERP has
no HL funding; no OI/liquidation/orderbook rows.

## Escalation (4th no-submission of 2026-06-10)

Same conclusion as the three earlier notes today: cached data is mined out.
Unblock one of: (1) real volume/OI/liquidation feeds, (2) longer cross-venue
funding history (OKX/Bybit churned to ~41 rows), (3) rotation exemption to
deepen the one live family (continuation/trend) with breadth — downloading the
remaining ~8 pyth perps (INJ, TIA, SEI, WIF, JUP, RENDER, BONK, PYTH) is minutes
of work and would raise xsect-momentum IR via breadth, but that is a Tech-side
improvement to the booked strategy, not a new signal.
