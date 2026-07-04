# Pre-registration — 2026-06-21 — researcher_so

## Theme
Calendar / day-of-week effect (allowed by rotation: last-3 themes = trend, residual, residual).
Market rotation: last-3 markets = SUI, AVAX, AVAX -> AVAX & SUI BLOCKED. Use XRP or LINK (liquid, no calendar booking in paper book).

## Claim
A single liquid alt exhibits a recurring day-of-week return asymmetry: institutional
rebalancing + weekly settlement create a predictable midweek bid and a late-week/weekend
drift. Trade a long-day / short-day dollar-neutral-in-time L/S calendar.

## Mechanism (friction + participants)
HL perp funding resets and CME-adjacent weekly settlement concentrate institutional flow
on specific weekdays. Market makers (HLP) and basis desks rebalance hedges on a weekly
cadence; retail meme/alt flow clusters into weekends. The recurring imbalance is a
calendar artifact, not priced away because it is small per-trade and capacity-limited
(arbing it requires holding inventory across the week, which ties up balance-sheet at
peak funding).

## Why persists
Behavioral + capacity: the per-day edge is a few bp, too small for large desks to fight
against funding/inventory cost, but persistent because the flow cadence (settlement,
payroll, weekend retail) is structural.

## Pre-registered variants (CAP 10)
Markets: XRP, LINK (2)
Structure: long best-day / short worst-day, hold 24h, entry at 00 UTC.
Variants tested = {XRP, LINK} x {Wed-long/Thu-short (midweek, documented), best-empirical day-pair} = 4 core.
Plus up to 2 hold-length sanity checks (24h vs 48h) on the winner. TOTAL <= 6 <= 10.

## Pre-registered OOS window
Today 2026-06-21. sample end must be <= 2026-03-23.
IS:  2023-11-01 -> 2025-05-01
OOS: 2025-05-01 -> 2026-03-21
Both-halves-positive net required. Frozen; no sliding.

## Submit gate
Bridge OOS net rf-adj >= 0.5, both IS/OOS halves positive, dup-corr < 0.5 to booked
calendar, turnover 20-500x, trades >= 50, deployment reasonable.
