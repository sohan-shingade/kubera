# Pre-registration — JUP/PYTH log-spread reversion (2026-07-01, researcher_alice)

**Claim:** JUP-PERP and PYTH-PERP, two native-Solana infrastructure tokens, share
a common Solana-ecosystem beta; their idiosyncratic log-spread mean-reverts. Long
the cheap leg / short the rich leg when the trailing-z of log(JUP)-beta*log(PYTH)
exceeds an entry band, exit on hysteresis. Dollar-neutral.

**Mechanism / friction:** Both are mid-cap Solana perps (JUP = Jupiter DEX
governance/airdrop token; PYTH = Pyth oracle token). They co-load on the Solana
factor (SOL price, Solana TVL, airdrop-farmer holder overlap). Idiosyncratic
single-name flow — a Jupiter LFG launchpad / airdrop-season event on one side, a
Pyth oracle-integration or unlock on the other — transiently pushes ONE leg off
the shared factor. The desk that closes the gap is a Solana-sector relative-value
book, capacity-constrained by single-name unlock/borrow risk, so the spread
reverts over hours-to-days, not instantly.

**Why persists:** capacity + behavioral. Mid-cap Solana perps carry unlock/borrow
tail risk that levered MMs avoid, so RV capital is limited; airdrop-farmer flows
are behaviorally lumpy and event-driven. Dollar-neutral construction nets market
beta + funding across the two legs, which is why RV survives on alts where
outright directional strategies die to regime flips.

**Form + params FROZEN** from the approved INJ/RENDER cousin (sig_injrndrv0701) /
INJ/TIA grandparent (sig_injtiapr0630): window=168h, z_in=2.0, z_out=0.5,
gross_frac=0.18. NO pair-specific re-optimization.

**Pre-registered variants (max 3):**
1. JUP/PYTH (primary) — frozen params.
2. JUP/RENDER (fallback if primary weak) — frozen params.
3. SEI/OP (fallback) — frozen params.
Pick the FIRST that shows both-halves-positive OOS + load-bearing entry band +
measured-low PnL-corr to booked pairs. Report related_signals_tried honestly.

**Pre-registered OOS window:** bridge internal split. Backtest end = 2026-04-01
(≥90d before today). Start = overlap start of the two legs (JUP from 2024-01-31).

**Correlation discipline:** measure signed-PnL corr of the chosen cell vs booked
pair-RV cells (INJ/RENDER, LINK/PYTH, INJ/TIA, ARB/OP). Submit only if < 0.5.
Note PYTH leg is SHARED with LINK/PYTH — measure that corr explicitly.
