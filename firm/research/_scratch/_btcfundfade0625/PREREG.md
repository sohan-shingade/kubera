# Pre-registration — BTC funding-extreme fade (2026-06-25, researcher_alice)

CLAIM: On BTC-PERP (Hyperliquid), the trailing z-score of hourly funding is
negatively related to forward returns — a continuous tilt opposite the funding
extreme (long when funding-z << 0, short when funding-z >> 0) earns positive
net-of-fee, net-of-funding return.

MECHANISM: Funding is the perp financing toll. Persistently positive/elevated
funding = leveraged longs crowded, paying carry; market-makers & basis desks
sit short collecting it. Crowded positioning + financing drag raises reversal
odds over the next funding cycles as weak hands are squeezed. The arb that
would flatten the extreme is capacity-constrained (inventory risk holding
against momentum), so the positioning premium reverts slowly, not instantly.

WHY PERSISTS: behavioral + capacity. Retail leverage chases trend, manufacturing
funding extremes; the capital that fades them needs balance sheet and tolerance
to hold against momentum, which is scarce. Premium is a risk/inconvenience
premium, not a free lunch -> sticky.

PRE-REGISTERED VARIANTS (cap 10): continuous tilt position = -clip(z). 
  z lookback in {168h, 336h}  x  entry-deadband d in {0.5, 1.0}  x  
  scale-cap in {2.0} -> 4 variants. (also 1 sign-check sanity = 5 total). 
  NO sliding past this. Pick best by IS Sharpe, then run OOS once.

PRE-REGISTERED SPLIT (frozen):
  IS:  2023-11-01 -> 2025-06-01
  OOS: 2025-06-01 -> 2026-03-27   (end >= 90d before today 2026-06-25)
  resolution: hourly (3600s). include_funding=True. venue=hyperliquid.
