# PRE-REGISTRATION — AVAX low-vol breakout continuation (2026-07-01)

Claim: On AVAX-PERP, a 48h channel breakout that fires OUT OF a compressed
168h-realized-vol regime (bottom 30% of trailing 30d) continues over ~2 days,
positive risk-adjusted LONG and SHORT, net of 5bp fees. Alpha = the low-vol
GATE, not the trend sign.

Mechanism: vol clusters; low-vol coil -> expansion is paced by dealer hedging.
Through a quiet range MMs/LPs accumulate short gamma fading both edges; a genuine
break of the prior 48h channel forces them to hedge WITH the move. AVAX
"trends through extensions" (reversion strategies documented dead on AVAX ->
this desk's overreaction-fade family failed here), so a gated break continues
rather than fades. Limit-to-arb: AVAX perp float, thin spot borrow, wide funding
to carry the fade side.

Why persists: behavioral/structural. Vol-target CTAs mechanically add exposure
as realized vol expands off compression; edge is episodic + alt-specific ->
capacity-limited, largest desks can't fully arb small compressed windows.

Family: low-vol-breakout-continuation. Booked cells = ETH (EthLowVolBreakoutCont),
SUI (sig_suilvbrk0623, OOS 1.098). This is 3rd cell -> fresh market. Expect
low signed-PnL corr to ETH/SUI cells (different underlying trend streams).

PRE-REGISTERED VARIANTS (cap 6, will not exceed):
  primary  = w48, rv168, ref720, p30, H48   (FROZEN SUI params, clean transfer)
  v2       = H72
  v3       = comp_pctl 40
  v4       = comp_pctl 40, H72
  v5       = w120 channel
  ablation = gate OFF (comp_pctl 100)  -> must show gate is load-bearing
Bonferroni n=6 -> per-test t ~ 2.6.

OOS WINDOW (frozen BEFORE data): full run 2023-11-01 -> 2026-04-01
(end >= 90d before today 2026-07-01). Report bridge rf-adj Sharpe over full
window as headline; verify BOTH time-halves positive (regime stability).
SUBMIT ONLY IF headline OOS >= 0.5 AND both halves > 0 AND gate load-bearing.
