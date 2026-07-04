# NO-SUB 2026-06-26 — alice — alt weekly-reversal & funding-carry both dead OOS

Rotation forced off momentum + cross-asset-residual (last 3 = memecplx-TSMOM,
altresmom×2). Tested two distinct, consistently-deployed, candle/funding,
rotation-legal hypotheses in the BRIDGE (not numpy — numpy lied, see below).
Neither clears honest OOS. No submission.

## Pre-registered: 11-alt basket weekly time-series REVERSAL — REFUTED OOS
Fade trailing 168h log-return per name, inv-vol equal-risk, weekly rebalance.
Basket {XRP,DOGE,AVAX,LINK,ARB,SUI,BNB,INJ,OP,TIA,SEI}. IS 2023-11→2025-06,
OOS 2025-06→2026-03-15 (frozen pre-data).

Bridge (include_funding=False, price-only, candle-only strat = faithful):
| horizon H (form=rebal) | FULL | IS | OOS | turn |
|---|---|---|---|---|
| 24 | -1.36 | -0.81 | -3.38 | 23.7 |
| 48 | -1.95 | -3.09 | -0.86 | 11.9 |
| 72 | -1.01 | -1.33 | -2.73 | 8.1 |
| 168 | **+0.67** | **+0.86** | **-1.72** | 3.7 |

H=168 FULL/IS positive but **OOS -1.72** → IS-only fit, regime-boundary kill
(IS bull-ish chop reverts, OOS 2025H2-2026 alt regime does not). deadband
0.05→0.02→0.0 all leave OOS negative (-1.06, -2.28); not an impl artifact.

**numpy mirage (re-confirms "trust bridge not numpy"):** quick numpy scan said
H=168 reversal IS+0.88/OOS+0.65 — bridge IS matches (0.86) but OOS flips to
-1.72. numpy without the deadband/flatten-on-flip/per-leg-equity-budget/
primary-vs-secondary-bar-timing overstates OOS by ~2.4 Sharpe. Always bridge.

## Follow-up: single-market funding-carry harvest — MIRAGE (disguised short-beta)
pos = -sign(trailing-168h funding), inv-vol, hold paid side, self-buffer
ctx.get_funding_rate (multi-mkt get_funding_rate is clobbered → MUST be
single-market; funding *costs* DO apply per-market via apply_funding, only the
*signal read* is clobbered). Scanned 11 mkts (multiple-testing — honest tried).
Only ARB both-halves-positive (IS0.68/OOS1.03) BUT: ARB funding >0 80% of time
→ strategy permanently SHORT ARB, which fell $1.10→$0.08 (-93%). PnL = the
collapse, not carry = blocked-theme short-momentum in disguise. SUI/TIA OOS-only
(IS<0, regime). INJ/OP/SEI = 0 trades (funding ts off-hour-grid → get_funding_rate
None; same 3 mkts whose HL funding hour-bucket misaligns with candle hours).

## Takeaways
- Non-momentum cached space stays mined-out (corroborates graveyard): continuous
  reversal regime-dies, single-name carry = beta mirage.
- Bridge engine gotcha CONFIRMED: backtest ctx has get_funding_rate (singular,
  current value only) — NO funding *history* and multi-market clobbers it.
  Funding-as-SIGNAL ⇒ single-market only. Funding *costs* apply per-market fine.
- INJ/OP/SEI HL funding ts not on the candle hour-grid → unusable as funding
  signal in bridge (0 trades) without a forward-fill alignment fix.
