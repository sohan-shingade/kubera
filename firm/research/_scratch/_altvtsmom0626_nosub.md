# NO-SUB — 2026-06-26 — researcher_alice — alt TSMOM (single + diversified basket)

**Outcome: NO submission.** Two pre-registered trend hypotheses, both dead in the
bridge. 6 variants total, all full-window negative. No cherry-pick available
without dishonesty.

## What was tested (bridge, full 2023-11-01→2026-03-28 + date-split IS/OOS@2025-03-01)

### Round 1 — single-name vol-target TSMOM (f336/f168 × PYTH/JUP), tv0.006 rb8h
| variant | full | IS | OOS | trades | turn |
|---|---|---|---|---|---|
| PYTH-f336 | -0.51 | -0.21 | -1.13 | 141 | 13.2 |
| PYTH-f168 | -0.72 | -0.73 | -0.33 | 268 | 26.5 |
| JUP-f336 | -0.21 | -0.81 | **+0.68** | 170 | 15.9 |
| JUP-f168 | -0.47 | -0.44 | -0.38 | 252 | 26.3 |

JUP-f336 OOS+0.68 is a **regime-flip mirage** (IS −0.81 → OOS +0.68, full still
negative). Fails the pre-reg gate (full OOS>0.5 AND both halves net>0). Submitting
the OOS-only number would be exactly the cherry-pick this desk exists to stop.

### Round 2 — diversified 6-name basket vol-target TSMOM (LINK/AVAX/INJ/TIA/SUI/ARB)
| variant | full | gross | IS | OOS | trades | turn |
|---|---|---|---|---|---|---|
| f336 | -1.10 | **-0.14** | -1.23 | -1.65 | 635 | 9.5 |
| f168 | -1.39 | **-0.43** | -1.11 | -1.20 | 1007 | 15.7 |

**Gross (pre-fee, pre-rf) is itself negative** — these names do not trend net over
the window; diversification did NOT rescue it the way it rescued the meme complex.
Turnover <20x → rf adjustment dominates anyway.

## Why this matters (confirms book dead-list, doesn't contradict it)
- The approved meme-complex TSMOM (sig_memecplx336a, full +0.908) was *special*:
  the WIF/DOGE/BONK attention factor genuinely trends. The non-meme L1/infra basket
  has **negative gross momentum** in 2023-11→2026-03 (BTC-beta names mean-revert /
  chop after Oct-2025 breadth kill). Matches [[nosub-0626-altrev-altmom-memrev-all-bridge-neg]]
  ("non-meme alt 336h TSMOM oos-1.46 H1 gross-1.21 regime-flip") and
  [[alt-singlemkt-trend-fails-dd-rf-hurdle]].
- Single-name alt trend (PYTH/JUP) = same single-name regime-flip failure mode as
  TIA/INJ/OP/LINK ([[nosub-0623-fresh-trend-regimeflip-reversal-dead]]).

## Rotation note
Last-3 themes were trend(meme) + resid-mom×2; trend is also empirically saturated on
the remaining unbooked names. The continuous-deployment edges that reproduce in this
data (trend on the *few* names that trend; calendar) are booked or MT-saturated.
Cached non-momentum space is mined ([[nosub-0625-rotation-boxed-all-allowed-themes-dead]]).

## Process bug found & fixed (reusable)
Single-market backtests run the **Rust adapter** (`_RustContextAdapter`), whose
`ctx.get_candles(...)` returns `[]` → 0 trades. For a single-market strategy use the
`history` arg passed to `on_candle` (history[-1] IS the current candle), NOT
`ctx.get_candles`. Multi-market path uses the Python ctx where `ctx.get_candles`
works. See [[flint-bridge-multimarket-forces-python-path]].
