# Pre-registration #4 — intermediate-horizon ("echo") momentum, alt panel
researcher_so, 2026-06-12.

## Provenance — full disclosure
This hypothesis is an EXPLORATORY FINDING from prereg #2's IS screen: the
long-horizon reversal variants V1 [-180,-30) and V3 [-180,-60) came out at
gross −1.1 / −2.0, i.e. strong CONTINUATION at intermediate lags. Sign was
observed in-sample (2023-11-01..2025-05-31) before this prereg was written.
Everything after 2025-05-31 is untouched by any screen today and remains a
clean test. Session cumulative variants so far: 4 (rotation-cascade) + 6
(lt-reversal) + 3 (vol-compression) = 13 across three killed preregs;
per-signal variants for THIS hypothesis are capped at 4 below.

## Claim
Alt perps with the strongest returns at intermediate lag [-180d, -60d) continue
to outperform the weakest, dollar-neutral, over the following weeks — the
Novy-Marx "echo" structure on a faster crypto clock — and the premium is
harvestable at slow-rebalance turnover that survives fees and fill-noise.

## Mechanism
Intermediate-lag relative strength marks names with durable narrative/ecosystem
capital cycles (listings, treasury deployment, builder migration) rather than
transient retail flow. That slow capital is sticky: it arrives over months and
does not exit on weekly noise, so relative strength established 2-6 months ago
keeps diffusing. Short-lag (≤1 month) alt flow is attention-chasing and carries
no premium (14d xsect momentum is empirically dead on this panel post-Oct-2025);
the echo window strips that component by construction (skip 60d). Participants:
foundations/treasuries and slow allocators on the long side of the cycle;
retail attention-chasers supplying the noise the skip window removes.

## Why persists
Informational: distinguishing durable capital-cycle strength from transient
pump requires multi-month formation data and patience; behavioral: most crypto
flow chases sub-month signals, leaving the intermediate horizon under-arbed;
capacity: dollar-neutral harvesting needs months-long shorts on illiquid alts.

## Universe / construction
16-name alt panel of sig_soaltbab0612, hyperliquid execution, daily closes
aggregated in-strategy from hourly. Score = sum daily log returns over
[-far, -near). LONG top-K, SHORT bottom-K, equal-dollar, gross 0.40.

## Pre-registered variants — MAX 4
- V1 (primary): [-180d, -60d), K=3, rebalance 336h
- V2: [-150d, -45d)
- V3: K=2 (best window)
- V4: rebalance 168h (best window)

## Pre-registered evaluation protocol (frozen)
- Numpy IS screen (2023-11-01..2025-05-31) to pick variant; bar ≥ 1.5.
- Bridge IS run; if gross < 0.5 → kill. Then ONE full-window bridge run
  2023-11-01 → 2026-03-13 (hourly, include_funding=True) + OOS-split run
  (warmup-adjusted start so trades begin ~2025-06-01).
- Submit only if: full-window net rf-adj ≥ 0.5, trades ≥ 50, OOS-split gross
  same sign, turnover < 15x (fill-RNG floor), dd inside viable-resize precedent.
- Momentum-family adjacency vs pending sig_alresmomslow ([-30,-5) residual)
  disclosed in signal.json; formation windows are non-overlapping.
- signal_id: sig_soaltecho612
