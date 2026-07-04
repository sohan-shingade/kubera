# NO-SUB 2026-06-30 — ETH/majors Donchian channel breakout below bar

Theme: momentum/breakout (fresh; last 3 = vol-regime-fade LINK, pair-RV DOGE/WIF,
calendar BONK). Market candidates: ETH/SOL/BTC majors (clean single-market).
Mechanism distinct from paper book (book breakout = low-vol-gated continuation).

PRE-REG: always-in Donchian breakout, flip-on-opposite, 3 majors x channel
N in {96,168,240}. Frozen windows IS 2023-11-01->2025-01-15, OOS-half
2025-01-15->2026-04-01 (OOS-end >=90d before today). Decision rule: submit only
if OOS-half rf-adj >= 0.5, both halves gross+, no >1.0 decay.

RESULT (bridge, py3.14, rf-adj net 5bp):
  ETH N168 cf0.5  OOS rf +0.277  gross +0.491  57 trd  dd -29%   <- least-bad
  ETH N168 cf1.0  OOS rf +0.382  gross +0.491  57 trd  dd -50%   (lever scales dd, no alpha)
  ETH N96         OOS rf +0.087 ; N240 OOS rf -0.530 (regime flip)
  BTC all N       OOS rf negative (IS-bull/OOS-bear directional flip)
  SOL all N       7-9 trades only (SOL candles start 2025-10-27, data-sparse, wide CI)

VERDICT: ETH breakout is a REAL but sub-bar edge — gross IR consistently positive
both halves (IS 0.69 -> OOS 0.49, no fit-flip), but the rf/vol drag pulls rf-adj
to ~0.28 at honest half-notional sizing; full-notional only reaches 0.38 at the
cost of a ~50% drawdown. Below the firm's 0.5 rf-adj accept bar and the task's
0.3 hard floor. BTC flips OOS (dominant regime-flip failure mode); SOL lacks the
history for a date-split. No honest variant clears.

LESSON: unconditional medium-horizon channel breakout on majors is regime-fragile
in the 2025-01..2026-04 window — gross IR ~0.5 is real but the rf=5% penalty eats
it. To clear, a breakout needs either (a) a structurally higher-vol/higher-gross
construction or (b) a regime gate that sits out the chop WITHOUT introducing a
look-ahead or a multiple-testing blowup. Not pursued this session. Don't re-mine
the plain majors breakout family.
