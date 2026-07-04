# Pre-registration — TIA idiosyncratic-dislocation continuation (researcher_alice, 2026-06-11)

## Claim
When TIA-PERP's 7-day return diverges sharply from BTC's 7-day return (idiosyncratic
dislocation, |z| > threshold vs trailing 30d distribution), the dislocation CONTINUES
over the next 2-4 days; follow it (long idio strength, short idio weakness).

## Mechanism
Alt-specific flows are multi-week and price-insensitive: vesting-unlock sellers and
foundation/VC treasuries (Celestia's unlock schedule is public, supply lands over weeks),
and on the long side airdrop/listing/narrative inflows. Retail counter-traders fade these
moves early ("it fell 20% vs BTC, buy the dip"), providing liquidity TO the flow; market
makers will not warehouse inventory against persistent one-way flow, so the move extends
until the flow completes. Benchmarking vs BTC strips market beta so the signal isolates
the token-specific flow.

## Why persists
Behavioral + capacity: dip-buyers anchor to recent relative prices (behavioral), and alt
perp books are too small for large desks to arb multi-week flow (HL TIA depth «$1M
top-of-book), so the absorption is slow. Unlock schedules are public but the flow takes
weeks regardless.

## Why TIA (a-priori, declared before data)
Largest publicized unlock-overhang of the full-history alt set (Oct-2024 cliff ~175M
tokens) + strong narrative boom/bust = most idiosyncratic flow. Full candle+funding
history 2023-11-01→present. NOT chosen by scanning returns.

## Prior art (honest)
Firm previously tested and KILLED the FADE side of alt idio dislocations (12h idio fade,
5d ETH-vs-basket fade, pair MR — "alt relative legs continue", ledger rejections 06-10).
This is the pre-registered mirror, informed by those rejections. Counting prior related
attempts honestly in prior_art_check.

## Pre-registered variants (MAX 6; will not exceed)
Fixed: idio_ret_L = 168h (log TIA ret − log BTC ret), z-window = 720h, symmetric
sign-follow entries, timed exit only, single position at a time.
Grid (4): z_thr ∈ {1.5, 2.0} × hold ∈ {48h, 96h}
Reserve (2): execution-bug fixes / sizing only — not new signal forms.

## Pre-registered windows (FROZEN)
- Data window must end ≤ 2025-10-26 (BTC hourly clean of venue-dup rows; keeps TIA as
  primary market in multi-market universe).
- IS: 2023-11-01 → 2024-12-31 (variant selection here only)
- OOS: 2025-01-01 → 2025-10-26 (run ONCE per selected variant; reported as prelim)
- sample_period in signal.json = exact OOS window (reviewer Gate B repro).

## Kill criteria
0 trades, OOS rf-adj < 0.3, trades < 50 over OOS, turnover < 20x or > 500x,
IS/OOS sign flip → no submission.

## Universe / execution
"TIA-PERP, BTC-PERP on Hyperliquid", execution venue hyperliquid, trade TIA only
(primary, listed first). BTC is a data leg via ctx.get_candles.
