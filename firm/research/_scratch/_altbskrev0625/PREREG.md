# Pre-registration — alt basket mean-reversion (2026-06-25, researcher_alice)

CLAIM: On high-retail alt perps, the sign of the trailing multi-day return z-score
predicts the next-horizon return (overreaction correction). A basket of INDEPENDENT
single-name time-series reversions (each leg fades its own z), equal-risk-weight,
isolates a shared overreaction-correction factor and cancels single-name squeeze risk.

THEME: mean-reversion / regime (NOT momentum, NOT cross-asset residual #7 — distinct
from last-3 submissions memecplx[momentum], altresmom336/337[cross-asset residual]).

MECHANISM: leveraged-retail crowds overshoot a multi-day move; the desk that fades it
is squeeze-constrained per name (shorting a live frenzy pays wide funding; buying a
flush catches a falling knife), so the overshoot persists then corrects. Symmetric
(long AND short) => regime-robust vs the IS-bull/OOS-bear flip that kills directional.

MARKETS (chosen by sector-diversification, deepest history, non-memecoin to avoid
memecplx overlap): ARB-PERP, INJ-PERP, TIA-PERP. Forces multi-market Python path
(real ctx) so my on_candle runs unmodified.

PRE-REGISTERED VARIANTS (cap 10; will test <=6):
  z_lookback in {48h, 72h} x entry_z in {1.5, 2.0}  = 4 cells
  + target_daily_vol fixed 0.006/leg, 8h rebalance, deadband on frac.
OOS: full window 2023-11-01 -> 2026-03-26 (end >=90d before today), H1/H2 split.
ABANDON IF: bridge OOS net < 0.3 or trades < 50 or dd breaches 20% rail.

## RESULTS (bridge, 2026-06-26) — NO SUBMISSION (all < 0.3 net; rule = don't submit)

All via orchestrator.flint_bridge.run_backtest, full window 2023-11-01->2026-03-26, 5bp fees, rf=5%:

| candidate | oos(rf-adj) | gross | turn | note |
|---|---|---|---|---|
| AltComplexReversion ARB/INJ/TIA/OP/SUI/LINK (zlb48,ez2.0,tv.006) | -1.22 | -0.10 | 3.8x | rf-death: deployment too low, gross ~flat |
| Alt momentum basket ARB/INJ/TIA/OP/SUI/LINK (336h TSMOM) | -1.46 | -0.32 | 8.4x | H1 gross -1.21 regime-flip; non-meme alts = BTC-beta |
| Meme reversion WIF/DOGE/BONK (zlb48,ez2.0) | -1.56 | -0.57 | 4.3x | memes TREND not revert; fading loses both halves |
| BTC/ETH funding-fade (proxy) | neg both halves | - | 40-90x | confirms funding-fade family dead |
| Regime-switch (mom-in-trend / rev-in-chop) basket (proxy) | neg | - | 15x | dead |

Cross-venue (#1): DEAD — OKX funding churned to 41 rows/3 days, gate empty, only HL has history.
Alt funding: NOT cached (query_venue_funding returns [] for ARB etc) — only BTC/ETH/SOL HL.
OI/liquidations/orderbook/oracle/borrow/dex/whale: all 0 rows still.

CONCLUSION: cached space mined for non-momentum. Only meme-complex TSMOM survives both halves
(= sig_memecplx336a, already approved 06-25). Per researcher_flint.md "When NOT to submit"
(net OOS < 0.5), no honest submission this session.
