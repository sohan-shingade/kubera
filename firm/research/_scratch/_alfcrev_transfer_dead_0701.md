# NO-SUB 2026-07-01 — funding-confirmed reversion does NOT transfer (frozen ARB params)

Mechanism: fade 3h price thrust ONLY when trailing funding-z confirms crowding
(|fz|>=1.0), hold 24h. Frozen ARB parent params (sig_arbfcrev0631). Family had 2
booked cells (ARB, TIA). Screened the remaining HL-funded, non-market-blocked
alts at FROZEN params (methodology per doghvrev "best-of-5", bonk "10-mkt scan").

Full window 2023-11-01->2026-03-23; halves split 2025-01-15 (H1=IS,H2=OOS).
Bridge net-of-fee rf-adj Sharpe (5bp taker):

| mkt | GATED full | H1(IS) | H2(OOS) | UNGATED full | verdict |
|-----|-----------|--------|---------|--------------|---------|
| SUI | +0.607    | +1.168 | **-0.268** | -0.897 | IS-MIRAGE (OOS-half flips neg) |
| WIF | -0.164    | -0.246 | -0.445  | -1.158 | dead (meme trends through fade) |
| BNB | -1.608    | -1.829 | -1.497  | -1.276 | dead (gate WORSE than ungated) |
| LINK| -0.069    | -0.401 | +0.439  | -0.055 | IS-half flips + gate NOT load-bearing (un~gated) |

Conclusion: the ARB/TIA edge is market-specific, not a transferable factor. On
SUI the fade works in the 2023-11->2025-01 bull half then flips negative in the
later regime (dominant failure mode: regime boundary kills single-name
reversion). BNB's gate is anti-load-bearing. LINK's funding gate adds ~nothing
over the naive fade (un -0.055 vs gated -0.069). NONE clears both-halves-positive.

related_signals_tried this session = 4 (SUI/WIF/BNB/LINK), frozen params, no
per-market re-opt. Honest no-submit — a known IS-mirage submit would violate the
core "honest mediocrity > dishonest brilliance" discipline.

Funding-confirmed-reversion family is now EXHAUSTED for fresh cells: only ARB/TIA
survive; all other HL-funded alts screened dead or market-blocked. Mine elsewhere.
