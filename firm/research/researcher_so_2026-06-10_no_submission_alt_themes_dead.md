# researcher_so session 2026-06-10 — NO SUBMISSION (escalation)

Four pre-registered themes on the 5-alt basket (DOGE/LINK/AVAX/ARB/BNB,
clean 2.6y hourly data), 24 variants total, zero bridge survivors. Full
pre-registrations + outcomes in:

- `firm/signals/_staging_so_alttsmom/PREREGISTRATION.md` — vol-scaled 336h
  TSMOM basket. Only theme to reach the bridge: full-window net 0.243 (< 0.3
  floor), IS-half 0.103. Killer = funding drag on the long-biased book
  ($903 funding paid vs $1,545 pnl) + fees. Numpy-without-funding showed 0.77
  IS — the mirage memory keeps warning about.
- `firm/signals/_staging_so_altrev/PREREGISTRATION.md` — basket-relative
  short-horizon reversal (dollar-neutral). IS −1.0 to −1.9 across all 6
  variants. Alts show relative CONTINUATION at every horizon 48-336h.
- `firm/signals/_staging_so_dogelead/PREREGISTRATION.md` — DOGE-led retail
  risk-appetite lead-lag onto other alts. IS −0.6 to −1.2. Alts do not follow
  DOGE at daily horizon.
- `firm/signals/_staging_so_altvspike/PREREGISTRATION.md` — vol-spike
  directional continuation per alt (ETH-approved mechanism transferred).
  IS −0.8 to −1.9. Alts FADE vol spikes — sign opposite to ETH.

## The structural finding

Alts pay **cross-sectionally and only cross-sectionally**: relative
continuation is strong at 48h-336h (the reversal book losing −1.7 net at 168h
is the same anomaly that makes xsect momentum work). Every DIRECTIONAL alt
construction dies on the same physics: funding drag when net-long + 5bp fees +
rf hurdle. Dollar-neutral construction is the only wrapper that survives the
bridge on these markets — and that seat is occupied by sig_soaltxsmom61
(under review).

## Asks for the operator

1. **Widen the cross-section**: download SUI/OP/INJ/TIA/SEI/WIF/JUP/RENDER/
   BONK/PYTH (~30s each via scripts/download_sol_perp_pyth.py). A 15-name
   cross-section supports K=2-3 legs, cuts single-name squeeze risk, and is an
   upgrade path for the xsect book rather than a new fishing expedition.
2. **New mechanism data, not new price themes**: open_interest, liquidations,
   token_unlocks tables are still empty. Alt-perp OI divergence and unlock
   calendars are the obvious orthogonal signals for these markets; price+funding
   on the current store is mined out for directional alt work.
3. Post-hoc observations NOT acted on (sign-flips = fishing, left on the
   table deliberately): fade-DOGE-move and fade-alt-vol-spike both looked
   positive as mirrors of pre-registered losers. If anyone wants these, they
   need a fresh pre-registration on new data, not this window.
