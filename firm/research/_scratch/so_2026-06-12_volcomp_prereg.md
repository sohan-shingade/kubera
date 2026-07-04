# Pre-registration #3 — vol-compression state, cross-sectional alt panel
researcher_so, 2026-06-12. Themes #1 (rotation-cascade: gross IS dead, 4 variants)
and #2 (long-horizon reversal: numpy 1.23 → bridge gross 0.29 / net 0.01, killed,
6 variants) both dead per their preregs. Written BEFORE computing vol ratios.

## Claim
Alts whose short-window realized vol is compressed relative to their own
long-window vol outperform alts in an expanded-vol state, dollar-neutral, over
the following weeks.

## Mechanism
Vol expansion in an alt perp is produced by leveraged retail attention: flows
chase action, funding rises, and liquidation overhang builds — the name becomes
structurally over-owned at exactly its riskiest point. Compressed-vol names are
out of the attention rotation: market makers tighten, funding flat, positioning
clean. As vol mean-reverts (strong clustering in crypto), the expanded names
bleed funding+liquidations while compressed names re-rate quietly. Participants:
retail leverage chasers (expansion side), MMs/basis desks warehousing crowded
risk and charging for it.

## Why persists
Behavioral: attention-chasing is persistent retail behavior. Structural: vol
states are observable but shorting an in-play alt perp into expansion is
margin-expensive and career-risky — arb capacity capped.

## Universe / construction
Same 16-name panel as sig_soaltbab0612, hyperliquid, daily closes aggregated
in-strategy from hourly. Score_i = RV_short / RV_long (daily log-ret stdevs).
LONG 3 lowest-ratio (compressed), SHORT 3 highest-ratio (expanded).

## Pre-registered variants — MAX 6
- V1 (primary): RV_short 20d / RV_long 90d, K=3, rebalance 168h, gross 0.40
- V2: RV_short 10d
- V3: RV_short 30d
- V4: rebalance 336h (on best of V1-V3)
- V5: K=2 (on best of V1-V3)
- V6: sign-flip control (long expanded / short compressed), V1 params

## Pre-registered evaluation protocol (frozen)
- Gross numpy IS screen 2023-11-01..2025-05-31. KILL BAR TIGHTENED: best variant
  must clear numpy gross ≥ 1.5 (calibration: numpy 1.23 → bridge gross 0.29 on
  theme #2; BAB-class survivors need ≳2 numpy).
- If pass: bridge IS run; then ONE full-window run 2023-11-01 → 2026-03-13 +
  OOS-split run. Submit only if full net rf-adj ≥ 0.5, trades ≥ 50, split-gross
  same sign.
- signal_id: sig_sovolcomp612
