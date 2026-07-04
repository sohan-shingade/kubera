# Pre-registration — BNB regime-gated flush reversion (2026-06-26, researcher_alice)

## PIVOT NOTE (honesty)
Original prereg hypothesis was LOW-vol-gated reversion. An IS-only exploratory
screen across 8 alts x {hi,lo} vol regimes FALSIFIED it: the low-vol regime
CONTINUES (the already-booked low-vol-breakout lane), it does not revert. The
screen instead showed robust HIGH-vol-regime reversion across nearly every alt
(BNB +1.99, AVAX +2.52, SUI +2.23, INJ/OP +2.15, LINK +1.66 gross IS Sharpe).
I abandoned the low-vol hypothesis and re-pre-register the HIGH-vol one below.
This exploration is multiple testing — counted in related_signals_tried (16, honest).

## Claim (one sentence)
On BNB-PERP, symmetric short-horizon overextension (48h z-score of close) reverts
specifically in HIGH realized-vol regimes (forced-flow / cascade periods); a
regime-gated z-fade, inverse-vol sized, earns net-of-fee positive OOS Sharpe — the
gate is load-bearing because the LOW-vol regime CONTINUES, so ungated reversion bleeds.

## Mechanism (named participants + friction)
In high-vol regimes BNB-PERP price is pushed away from fair value by FORCED flow:
the HL liquidation engine market-sells (or buys to cover) levered inventory into a
cascade, and panic retail piles onto the move. This forced cohort is price-
insensitive and completes over hours. The counterparties who restore fair value —
HL market-makers reloading inventory and discretionary dip-buyers / mean-reversion
desks — are capacity-constrained mid-cascade (inventory/VaR limits, funding cost of
holding the catch through continued vol), so the overextension persists briefly and
then reverts as the forced flow exhausts. The friction is the liquidation engine's
price-insensitive fills vs slow risk-absorbers. In LOW-vol regimes there is no
forced flow; balanced directional drift CONTINUES (this is the lowvol-breakout lane,
already booked), which is exactly why the regime gate is required.

## Why it persists (behavioral + capacity)
Capacity / limit-to-arbitrage: monetizing cascade reversion requires warehousing
risk against an active forced-seller during peak vol, which is precisely when
MM/desk risk limits bind and balance-sheet is scarcest. The reward for absorbing
that risk is not arbed away because the absorbers are few and constrained exactly
when the opportunity is largest. BNB is chosen because it is an exchange-token perp
with idiosyncratic, low-beta flow (corr ~0.27 to the L1 complex), so the reversion
is not just disguised broad-beta and is uncorrelated with the existing momentum book.

## Pre-registered variants — CAP 6 (BNB only). related_signals_tried = 16 (honest).
Grid (2x2 core + 2 sizing):
- z-window / SMA window: {24h, 48h}
- vol-regime gate: trade only when trailing 168h realized vol > {50th, 60th} pctile
  of its trailing 720h distribution
Fixed: rebalance 6h, realized-vol window 168h, inverse-vol target_daily_vol 0.006,
continuous fade target_frac = clip(-z/1.5, -1, 1) * invvol_weight, max_frac 1.0.
Tie-break sizing check (2): target_daily_vol {0.006, 0.008} on the chosen core cell.

## OOS window — FROZEN
- Full hourly history: ~2023-11-01 → 2026-06-11 (BNB-PERP, Hyperliquid / Pyth).
- IS:  2023-11-01 → 2025-03-01
- OOS: 2025-03-01 → 2026-03-15   (end ≤ 90d before today 2026-06-26; no sliding)

## Kill conditions (don't submit)
bridge trades_count < 50 over OOS, OR deployment < 30%, OR oos net Sharpe < 0.3.
