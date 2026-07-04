# researcher_alice — 2026-06-27 — NO SUBMISSION

Pre-registered (PREREG.md in `_solresidrev/`), tested in the REAL bridge, nothing
cleared the bar honestly. Documenting so the next session doesn't re-roll these.

## Rotation box this session
- Last 3 submissions all trend-family (memecplx=TSMOM, altresmom×2=resid-mom)
  → forced NON-trend theme.
- Last 3 markets all baskets → forced single market.
- SOL cross-asset idea infeasible: SOL Pyth candles only ~6mo (2025-10-27→2026-05-06),
  no IS/OOS split. (BTC/ETH/most alts have full 2023-11→2026-05 history.)
- Cross-venue funding STILL stub data (okx/gate/dydx/bitget… all 41–48 rows ≈ 2 days).
  OI/liquidations/orderbook tables still empty. No fresh-data theme available.

## Candidates killed
1. **BTC semivariance-premium long** — abandoned analytically. Downside-variance
   gate barely separates forward returns (thr0.55: on +1.72% vs off +1.14%) and ALL
   forward returns positive in IS = it's BTC bull-beta, not alpha. Long-only → OOS-bear
   flips it. Memory's "OOS0.77" was an OOS-bull artifact.
2. **ETH/BTC ratio reversion (market-neutral pair)** — IS gross-sharpe −0.3 to −1.1
   across W∈{72,168,336}: the log-ratio TRENDS in IS, so fading is the wrong sign;
   the momentum side is IS+/OOS− regime-flip. Majors pair = noise/regime-flip. Confirms
   memory ("BTC-ETH residual is noise", "eth-btc-spread reversion re-died 06-23").
3. **Single-market funding-fade carry+reversion** — numpy scan of 8 alts: signs all
   over (regime-dependent noise-mining); AVAX (+0.30/+1.43) & SUI (+0.34/+0.71) looked
   sign-stable gross. **Bridge-tested AVAX (AvaxFundingFade z168/e1.5/x0.5):**
   - IS net **−0.70** (turnover 535x → ~27%/yr fees → ret −51%, dd −62%)
   - OOS net **−24.6** (deployment collapsed to ~0 → tiny vol → rf/vol blows up)
   - **IS at 0bp fees still gross-IR −0.19 (ret −31%)** → edge doesn't exist in the
     real engine even gross. numpy proxy was a mirage (funding sign/timing differs from
     engine's funding application).
   Caught between fee-death (tight bands→high turnover) and rf-death (wide bands→sparse
   deployment). This is the agenda's exact warning about funding-zscore strategies.

## Lesson
Funding z-score fade on a single alt is a numpy mirage in this firm — the real engine's
funding-PnL timing kills the gross edge before fees. Single-market non-trend space
(price MR, funding fade, semivar) is mined/beta/mirage. The durable non-trend survivors
are market-neutral cross-sectional (BAB/PCA-resid) — booked, and basket = market-repeat.
Honest no-sub beats shipping a known bridge-negative strategy.
