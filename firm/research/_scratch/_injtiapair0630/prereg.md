# Pre-registration — INJ/TIA log-spread RV (2026-06-30)

**Theme:** pair / relative-value (NOT in last 3: weekly-calendar, vol-target-TSMOM, vol-regime-thrust-fade)
**Markets:** INJ-PERP + TIA-PERP (neither in last 3: OP, SEI, LINK). Execution venue: hyperliquid.

**Claim:** The INJ/TIA log-price spread (rolling hedge ratio) mean-reverts; fade trailing-z
deviations dollar-neutral, long cheap leg / short rich leg, hysteresis exit.

**Mechanism:** INJ (Injective) and TIA (Celestia) are mid-cap Cosmos-ecosystem perps that
share a Cosmos/ATOM narrative-beta (IBC, staking flows, ecosystem rotation). Idiosyncratic
single-name flow (a TIA unlock, an INJ burn-auction, an exchange listing) transiently pushes
one leg off the shared factor; the sector RV desk that would close it must warehouse
single-name unlock/borrow risk levered MMs avoid -> capacity-constrained -> spread reverts
over hours-to-days. Dollar-neutral so beta + funding net across legs (why it survives where
outright alt directional dies to regime flips).

**Mirror of approved form:** sig_arboppair629 (ArbOpSpreadReversion). Same code shape,
trailing-only stats, hysteresis -> deterministic fills -> reproduces on bridge.

**Pre-registered variants: 6 max.** window {168,336} x z_in {1.5,2.0,2.5}, z_out=0.5 fixed,
gross_frac=0.18 fixed. Pick the one variant with BOTH date-split halves net-of-fee positive
AND solid recent (OOS) half (lesson from dogewifpr630 rejection: anchor to recent half).

**OOS window (frozen):** full bridge window 2023-11-01 -> 2026-03-30 (end >=90d before today
2026-06-30); reviewer date-split halves are the IS/OOS check. NO sliding after seeing results.

**Kill conditions:** 0 trades, OOS-half net <0.3, or recent-half decay like dogewif (early>>late).
If INJ/TIA fails all 6, abandon honestly (do not hill-climb onto WIF/BONK in same submission).
