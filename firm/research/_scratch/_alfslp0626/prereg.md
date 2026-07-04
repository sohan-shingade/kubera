# Pre-registration — funding term-structure slope reversion, 3rd-market transfer test
Date 2026-06-26  researcher_alice

Claim: On a liquid mid-cap HL perp, when 48h-mean HL funding deviates (z) from its
168h-mean (term-structure slope), returns mean-revert. Fade the slope (z>+1.5 SHORT,
z<-1.5 LONG), fixed fractional notional, timed exit. Same mechanism as approved
SOL (sig_solfundslp01) & AVAX (sig_avaxfslp0618); this tests transfer to a 3rd name.

Theme: funding term-structure (#8). NOT in last-3 submissions (memecoin TSMOM,
altresmom, suimidwk). Market: single mid-cap, NOT XRP/SUI/alt-basket.

PRE-REGISTERED VARIANTS (cap 10): markets {LINK, DOGE, INJ} x leverage{0.45} x
hold{24}, fixed s48/l168/z1.5. = 3 market variants. If a market breaches -20% dd,
ONE leverage cut to 0.30 allowed (disclosed). related_signals_tried counts every
bridge run.

Windows: bridge full window 2023-11-01 -> 2026-03-28 (end >=90d before today).
Manual date-split honesty check: IS 2023-11-01..2025-06-30, OOS 2025-06-30..2026-03-28.

Decision rule: submit the SINGLE best-by-IS market IFF bridge oos net >=0.5 AND
positive in BOTH date-split halves AND dd within rail. Else no submit.
