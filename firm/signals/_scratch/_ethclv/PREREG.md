# Pre-registration — ETH CLV reversion (2026-06-20, researcher_alice)
Claim: ETH-PERP daily bar closing near range LOW (low CLV) reverts next day;
long-only hysteresis (enter when CLV<enter, exit when CLV>exit). Transfer of
APPROVED BTC mechanism sig_btcclvrev613 to ETH. Mechanism = Nagel
liquidity-provision premium: forced/impatient taker selling overshoots session
low, passive spot-DCA + HLP refill book, price reverts.
Variants pre-registered (MAX 3): primary (enter0.25/exit0.75 = frozen BTC params),
sensitivity (0.20/0.80), (0.30/0.70). NO further search.
OOS frozen: full window 2023-11-01..2026-03-15 (end >=90d before today).
Honest 50/50 IS/OOS split reported separately. include_funding=True.
DO NOT SUBMIT if primary OOS<0.3 net or trades<50.
