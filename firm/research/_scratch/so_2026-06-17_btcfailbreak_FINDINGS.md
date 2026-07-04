# Findings — BTC failed-breakout reversal — NO SUBMISSION (2026-06-17)

Prereg: so_2026-06-17_btcfailbreak_prereg.md. Market BTC-PERP hourly, window
2023-11-01..2025-10-26 (venue-dup-clean), IS screen 2023-11-01..2024-11-01.

## Result: DEAD both directions
**FADE (pre-registered, 6 variants)** — all IS net negative, both-sided GROSS
negative (−1.1 to −1.8 gross). Intrabar-rejected breakouts do NOT revert; the
trapped-cohort unwind thesis is wrong on BTC.

| var | n | h | leg | IS net | IS gross | tr | turn |
|---|---|---|---|---|---|---|---|
| fade v1 | 72 | 24 | LS | −1.285 | −1.142 | 153 | 365 |
| fade v4 | 168| 48 | LS | −1.978 | −1.836 | 76 | 223 |
| fade v5 | 72 | 24 | L  | −0.124 | +0.065 | 67 | 140 |

**CONTINUATION (sign-flip, 6 more — un-pre-registered)** — best was N168/H48
both-sided IS net 0.909/gross 1.055. Ran the pre-registered TRUE-OOS holdout:
- IS (2023-11..2024-11):      net +0.909
- TRUE-OOS (2024-11..2025-10): net **−0.316**  ← sign flip
- FULL window:                net +0.344 (mirage average hiding the collapse)

Textbook BTC trend/continuation IS-mirage — matches [[doge-vol-compression-breakout-dead]],
[[btc-majors-volscaled-tsmom-dead]], [[mined-out-0602-regime-donch-exhausted]].

## Decision
NO SUBMISSION. related_signals_tried would be 12 with a direction that was flipped
after seeing IS. Honest no-sub. Failed-breakout cell (both fade + continuation) is
closed on BTC; don't re-fish.
