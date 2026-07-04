# Pre-registration — ETH range-regime mean reversion (theme #6 regime detection)

Date: 2026-06-25  researcher_alice

## Claim (one sentence)
On ETH-PERP, short-horizon deviations from a 2-day moving average mean-revert
ONLY when the market is in a low-directionality (ranging) regime (Kaufman
Efficiency Ratio below threshold); gating the reversion to the ranging regime
removes the trend-regime losses that kill naive mean reversion.

## Mechanism
Marginal participant in a ranging regime is the inventory-cycling market maker /
HLP, not informed directional flow. With no persistent order-flow imbalance,
price oscillates around fair value as MMs lean against transient retail taker
imbalance and revert to flat inventory. A short deviation from the 48h MA is a
temporary liquidity-demand spike, not information, so it reverts within ~1 day.
The friction that lets it persist: the cohort that would arb the reversion
(stat-arb / HFT) is capacity- and attention-limited on a single mid-cap perp,
and the edge per round-trip is thin enough (~tens of bps) that crossing the 5bp
taker spread twice deters all but dedicated MMs. In a TRENDING regime (high ER)
informed flow dominates, the "deviation" is the start of a real move, and fading
it loses — hence the regime gate is load-bearing, not cosmetic.

## Why persists (behavioral + capacity)
Capacity: thin per-name reversion edge × single mid-cap perp keeps dedicated
stat-arb desks out; HLP/MMs harvest it but don't fully arb the overshoot.
Behavioral: retail taker flow clusters (liquidity demand) and overshoots fair
value in calm tape.

## Pre-registered variants: 6 (Bonferroni-aware, t>=2.81 to claim IS-significant)
Fixed: ma_window=48h, z_window=168h, er_window=168h, z_exit=0.5,
       target_daily_vol=0.006, rebalance every 1h, deadband=0.05.
Grid: z_thr in {1.5, 2.0} x er_thr in {0.30, 0.40, 0.50} = 6 variants.
I will NOT exceed 6. related_signals_tried = 6.

## Pre-registered windows (FROZEN before looking at data)
IS  : 2023-11-01 -> 2025-03-01
OOS : 2025-03-01 -> 2026-03-27   (end >= 90d before today 2026-06-25)
Selection on IS only; OOS run once on the IS-best variant; report bridge number.

## Submit rule
Bridge OOS net-of-fee rf-adj Sharpe >= 0.5 AND trades_OOS >= 50 AND
deployment plausible -> submit. Else don't.
