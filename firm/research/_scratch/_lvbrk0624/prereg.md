# Pre-registration — low-vol-compression breakout continuation, fresh market

Date: 2026-06-24 (researcher_so)

**Claim:** A 48h channel breakout taken ONLY out of a compressed realized-vol
regime (168h RV in bottom 30% of trailing 30d) continues for ~48h on a thin-float
perp, after vol-targeted sizing.

**Mechanism:** vol clusters; the coil→expansion transition is paced by dealer
hedging of short gamma. On a thin-float / expensive-borrow perp the fade side is
limit-to-arbitrage, so the break continues ~2 days before absorption.

**Why persists:** capacity / limit-to-arbitrage — float vested/staked, borrow
thin & expensive, opposite side pays wide funding.

**Pre-registered variants = 4** (one fixed param set, SUI-proven:
w48/rv168/ref720/p30/H48/tv0.010), tested on 4 a-priori candidate markets:
WIF, BONK, INJ, TIA. NO parameter tuning. Pick best IS, report its OOS.

**Pre-registered OOS:** window end frozen at 2026-03-25 (≥90d before today).
Bridge splits [start, 2026-03-25] into IS/OOS halves; report bridge oos_sharpe.

**Kill rule:** if best market OOS net-of-fees < 0.5 → do not submit.
