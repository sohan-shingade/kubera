# Pre-registration — alice 2026-06-22

THEME: time-series momentum (vol-targeted TSMOM). Rotation-legal: last 3 themes were
calendar (XRP, rej), reversion (LINK), residual (TIA) — trend not in last 3.
Paper book has NO alt-TSMOM strategy → not a paper-book mechanism dup.

WHY DIFFERENT MARKET (not 5th DOGE/BNB/SEI/SUI clone): existing trend book is
meme(DOGE)/exchange(BNB)/L1(SEI,SUI). Pick an idiosyncratic non-L1-beta token with
full 2.6y history to add breadth + keep dup-corr low and dodge the trend-family MT
crowding that just rejected sig_13369c6582e9 (DOGE).

CANDIDATE MARKETS: ARB-PERP, OP-PERP, INJ-PERP (all full history ~2.6y).

PRE-REGISTERED VARIANT GRID (cap = 6, will report tried = exactly what I run):
  markets {ARB, OP, INJ} x target_daily_vol {0.007, 0.009}
  fixed: formation_h=336, vol_window_h=336, rebalance_h=24, max_frac=1.0, long_short.
SELECTION RULE: pick the single best by bridge OOS net-of-fees, SUBJECT TO rails:
  dd >= -25%, turnover in 20-500x, OOS trades >= 50, BOTH IS & OOS halves net-positive.
  If none clears -> NO SUBMIT.

OOS WINDOW (frozen): full backtest 2023-11-01 -> 2026-03-24 (end >= 90d before today
2026-06-22). Bridge computes its own IS/OOS split; I additionally require both halves +.

---
## RESULT — trend grid DEAD (6/6 fail). NO SUBMIT from trend.
ARB tv.009 best: full 0.229 but h1 +0.93/h2 -0.51 sign-flip, turn 17.7x (<20 floor).
OP/INJ negative net. Confirms alt single-mkt TSMOM fails (turnover<20 + regime fragility).

## PIVOT PRE-REG #2 (fresh, cap=6): vol-scaled Donchian breakout
Mechanism differs from TSMOM-sign: channel-breakout entry trades more (fixes <20x
turnover) and is gated (only acts on confirmed range break -> may survive chop where
always-on sign flips). Proven engine on ETH (alethdonch48 OOS 1.04 both halves).
GRID: markets {ARB,OP,INJ} x channel_h {168} x hold_h {48} x vol-scaled size,
  tv {0.008, 0.012}  => 6 cells. Same rails + both-halves rule. None clears -> NO SUBMIT.

---
## RESULT #2 — Donchian breakout grid DEAD (6/6 fail). NO SUBMIT.
After fixing off-by-one (bridge `history` INCLUDES current candle; channel must use
history[:-1]), breakouts fire (163-174tr, turn 24-40x in range). But:
  ARB tv.012: net 0.328, h1 +0.83 / h2 -0.18  -> OOS half NEGATIVE
  OP: negative all windows
  INJ tv.012: h1 +1.01 / h2 -1.37  -> violent sign-flip
Every alt: h1+ (2024 bull) / h2- (2025-26 chop/bear). Regime-flip wall.

## SESSION VERDICT: NO SUBMIT (12 variants, 2 mechanisms, 3 markets all regime-flip).
Alt single-market directional (TSMOM-sign AND Donchian-breakout) is dead in the
current regime — works in 2024 bull half, dies in 2025-26 half. Matches the firm's
"regime boundary kills directional" wall. Escalate: need new data / non-directional
lane unblocked, not a 13th variant.
