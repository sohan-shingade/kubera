"""Kubera ↔ Flint integration bridge.

Turns Kubera strategy artifacts into Flint-runnable strategy files, drives
Flint's backtest + paper-trading engines, and surfaces fills back into
Kubera's ledger. Live deployment is scaffolded only — see deploy_live().

Data architecture (Flint convention):
- Pyth is the canonical source of truth for all PRICES (OHLC candles for
  SOL/BTC/ETH/etc.), regardless of which venue the strategy trades on.
  Pyth has clean history back to 2023+ at any standard resolution.
- Per-venue providers (Hyperliquid/Drift/CCXT) cover what is genuinely
  venue-specific: funding rates, trading volume, orderbook snapshots.
  Bridge currently only needs OHLC, so Pyth alone is wired in `_ensure_candles`.
- Live execution venue ≠ price source. A `universe` of "SOL-PERP on Drift"
  means Drift is the trade venue; Pyth is still the price source.

Public API:
    apply_flint_migrations(ledger_path)
    generate_strategy_code(strategy_artifact, output_dir)
    run_backtest(strategy_path, config)
    start_paper(strategy_path, config)
    poll_paper_fills(venue_paper_id, since)
    poll_live_fills(venue_live_id, since)
    deploy_live(strategy_path, config)              # raises NotImplementedError
    list_flint_paper_session_ids(api_base=...)      # for orphan reconciliation

Implementation notes for future maintainers:
- Backtest path uses in-process flint imports; no subprocess.
- Paper start uses HTTP (flint serve must be running); paper polling reads DuckDB.
- Live polling reads DuckDB. Live start is intentionally not implemented:
  Flint provides LiveDriftContext etc. but no LiveTradingEngine analog of
  PaperTradingEngine. Adding the host loop is platform work, out of bridge scope.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Migrations
# ---------------------------------------------------------------------------

def apply_flint_migrations(ledger_path: Path) -> None:
    """Add bridge-specific columns to ledger tables. Idempotent.

    strategies:
      venue_paper_id        TEXT  — Flint paper session_id.
      venue_live_id         TEXT  — Reserved for live deployment.
      last_paper_poll_ts    TEXT  — ISO timestamp of last fill seen
                                    (NOT poll wall-clock; brief §"Failure
                                    modes": fill duplication).
    paper_fills:
      is_mock               INTEGER  — 1 if written by mock_tick_paper_trading
                                        (random-walk synth), 0 if from
                                        _real_tick_paper_trading (Flint fills).
                                        Dashboards/aggregates should filter on
                                        this to avoid contaminating real P&L
                                        with mock-mode noise (RUNBOOK §9.3).
    """
    conn = sqlite3.connect(ledger_path)
    try:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(strategies)")}
        if "venue_paper_id" not in existing:
            conn.execute("ALTER TABLE strategies ADD COLUMN venue_paper_id TEXT")
        if "venue_live_id" not in existing:
            conn.execute("ALTER TABLE strategies ADD COLUMN venue_live_id TEXT")
        if "last_paper_poll_ts" not in existing:
            conn.execute("ALTER TABLE strategies ADD COLUMN last_paper_poll_ts TEXT")

        fill_cols = {row[1] for row in conn.execute("PRAGMA table_info(paper_fills)")}
        if "is_mock" not in fill_cols:
            # DEFAULT 1 for existing rows: older paper_fills were all mock-mode
            # random walks. New rows from either path set it explicitly.
            conn.execute("ALTER TABLE paper_fills ADD COLUMN is_mock INTEGER NOT NULL DEFAULT 1")
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class UnsupportedSignalError(ValueError):
    """Raised when generate_strategy_code can't translate a formula.

    The formula string is included in the message so the scheduler can log
    it and so the parent signal can be flagged for human review.
    """


# ---------------------------------------------------------------------------
# Formula classification
# ---------------------------------------------------------------------------

# Each pattern is checked in declaration order; first match wins.
# Patterns are deliberately liberal — Kubera signal formulas are pseudocode,
# not formal grammar. Add new patterns here as new signal shapes show up.
#
# Funding patterns MUST come before the generic zscore pattern so a formula
# like "z = (funding - mean_30d) / std_30d" routes to the funding-aware
# template rather than the close-price template.
#
# cross_sectional_funding MUST come before funding_zscore so that a multi-market
# rank/MAD/median-across formula doesn't degrade into a single-market z-score
# template (which would silently throw away the cross-sectional signal).
# It uses lookaheads to require BOTH "funding" AND a cross-sectional vocabulary
# token in the same string — funding alone goes to funding_zscore, cross-sectional
# alone (e.g. CAR/SUE on equities) falls through to None.
_FORMULA_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # cross_sectional_funding FIRST — it's the MORE SPECIFIC match (requires
    # cross-sectional vocabulary AND funding). Putting it before funding_vol_regime
    # prevents a production bug (sig_4d45f7c04bca on 2026-04-21) where a rank-
    # based carry formula with a `fmean_72_t_m` variable was routed to vol-regime
    # because the vol-regime pattern accidentally matches `fmean_\d+` variable
    # names common in cross-sectional work. Results in wrong template + zero
    # trades.
    ("cross_sectional_funding", re.compile(
        # Gate: "fund"/"funding"/"funded" anywhere. No \b — regex word boundary
        # doesn't fire at letter-underscore transitions, so \bfunding\b would
        # miss variable names like `funding_72h_i` or `hourly_funding_rate`
        # that researchers routinely use. "refund" matching is acceptable noise.
        r"(?=.*fund(?:ing|ed)?)"
        r"(?=.*(?:"
        r"cross[-_ ]?section|"                                       # cross-sectional / cross_section
        r"MAD[-_ ]?(?:across|universe)|MAD\s|MAD$|"                  # MAD across / MAD_across
        r"median[-_ ]?across|"                                        # median across / median_across
        r"median\b.*\bacross\b|"                                      # ... or spaced form
        r"argmax_m|argmin_m|\bhot_m\b|\bcold_m\b|"                   # per-universe rank operators
        r"\brank\b.*(?:perp|fund|universe|asset|coin|market)|"       # rank funding / rank perps (drop \b on noun)
        r"(?:bottom|top)[-_ ]?(?:quartile|quintile|decile)|"          # quartile/quintile/decile phrasings
        r"long.{0,40}bottom.{0,120}short.{0,40}top|"                  # long bottom k, short top k
        r"short.{0,40}top.{0,120}long.{0,40}bottom|"
        r"short.{0,40}hot.{0,120}long.{0,40}cold|"                   # short hottest / long coldest
        r"long.{0,40}cold.{0,120}short.{0,40}hot"
        r"))",
        re.IGNORECASE | re.DOTALL,
    )),
    # funding_vol_regime: directional carry gated by low funding-vol regime.
    # Now listed AFTER cross_sectional_funding so a formula containing BOTH
    # rank-language and vol-variable-names routes to cross-sectional first.
    ("funding_vol_regime", re.compile(
        r"(?=.*fund(?:ing|ed)?)"  # gate: any "fund" variant (matches funding_72h_i etc.)
        r"(?=.*(?:"
        r"rolling_pct_rank|pct_rank|percentile[-_ ]?rank|"   # rank of vol — distinctive
        r"fund(?:ing)?[-_ ]?vol|vol[-_ ]?of[-_ ]?fund|"      # literal "funding-vol" / "vol of funding"
        r"\bfstd\b|fstd_\d+|fmean_\d+|"                       # variable name conventions
        r"low[-_ ]?vol.*regime|vol[-_ ]?regime"
        # NOTE: do NOT include bare "rolling_std" — that also appears in
        # funding_zscore formulas (e.g. rolling_std_30d(funding) for the
        # z-score denominator). Vol-regime needs the rank/quantile angle.
        r"))",
        re.IGNORECASE | re.DOTALL,
    )),
    ("funding_zscore", re.compile(
        r"\bfunding\b.*(\bz[\s_]*=|z[-_ ]?score|std)|"
        r"(\bz[\s_]*=|z[-_ ]?score).*\bfunding\b|"
        r"\bfund(ing)?[_ ]z\b",
        re.IGNORECASE,
    )),
    # bar_thrust_reversion: TR z-score + close-position-in-bar mean reversion
    # with timed exit. Must come BEFORE generic zscore — otherwise a formula
    # like "TR z-score" matches zscore on the surface keyword and the bridge
    # silently throws away the bar-internal mechanic (production bug
    # 2026-04-19, sig_sel3ncp1hxgf). Distinctive markers: true-range / TR_t
    # variable, (high-low)/close OR (close-low)/(high-low) formulas, or
    # close-position-in-bar / cp_t variables. The presence of ANY of these
    # tells the classifier "this is bar-internals, not just close price".
    ("bar_thrust_reversion", re.compile(
        r"(?:"
        r"true[-_ ]?range|"                                          # "true range" / "true-range" / "true_range"
        r"\btr_t\b|\btrz_t\b|\btr_\d+|"                              # tr_t, trz_t, tr_72 var conventions
        r"\(\s*high[^)]*-\s*low[^)]*\)\s*/\s*close|"                 # (high - low) / close
        r"\(\s*close[^)]*-\s*low[^)]*\)\s*/\s*\(\s*high[^)]*-\s*low|"  # (close - low) / (high - low)
        r"close[-_ ]?position[-_ ]?in[-_ ]?bar|close[-_ ]?position|"
        r"\bcp_t\b"
        r")",
        re.IGNORECASE | re.DOTALL,
    )),
    ("zscore", re.compile(r"\bz[\s_]*=|z[-_ ]?score|\(.*-\s*mean.*\)\s*/\s*std", re.IGNORECASE)),
    ("rsi",    re.compile(r"\brsi\b", re.IGNORECASE)),
    # momentum: literal word OR `mom_NNh` variable convention OR cumulative
    # log-returns (sum of log-returns is the canonical momentum signal).
    # The `mom_` alternative needs no \b before "mom" because it's a unique
    # token; \d+ enforces a horizon suffix to avoid matching unrelated text.
    ("momentum", re.compile(
        r"\bmomentum|\brate[-_ ]of[-_ ]change\b|\broc\s*\(|"
        r"\bmom_\d+|sign\s*\(\s*mom_|"
        r"\bsum\b.*\blog[-_ ]?return|\blog[-_ ]?return.*\bsum\b",
        re.IGNORECASE | re.DOTALL,
    )),
]


def classify_formula(formula: str) -> Optional[str]:
    """Map a Kubera signal formula to a known template name.

    Returns one of {"zscore", "momentum", "rsi"} or None if no pattern matches.
    Pure function — no I/O, no exceptions.
    """
    if not isinstance(formula, str) or not formula.strip():
        return None
    for name, pat in _FORMULA_PATTERNS:
        if pat.search(formula):
            return name
    return None


# ---------------------------------------------------------------------------
# Strategy code generation
# ---------------------------------------------------------------------------

# Lookback parser: turns "30d", "24h", "14m" into an integer count of bars
# at the bridge's default 1-hour resolution. Falls back to a sane default
# if the string is malformed (we don't want to fail the whole pipeline on a typo).
_LOOKBACK_RE = re.compile(r"^\s*(\d+)\s*([dhm])\s*$", re.IGNORECASE)
_DEFAULT_LOOKBACK_BARS = 30
_BARS_PER_UNIT_AT_1H = {"d": 24, "h": 1, "m": 1}  # m=minute treated as 1 bar each (kept for parser symmetry)


def _parse_lookback_to_bars(lookback_window: str) -> int:
    m = _LOOKBACK_RE.match(lookback_window or "")
    if not m:
        return _DEFAULT_LOOKBACK_BARS
    value = int(m.group(1))
    unit = m.group(2).lower()
    return max(2, value * _BARS_PER_UNIT_AT_1H.get(unit, 1))


_HEADER = '''"""Generated by kubera.orchestrator.flint_bridge from signal {parent_signal_id}.

DO NOT EDIT BY HAND. Regenerate via the Tech agent / scheduler.
Source artifact: {strategy_id}
"""
from __future__ import annotations
from typing import List, Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side
'''


def _render_zscore(strategy_id: str, parent_signal_id: str, lookback: int, entry_z: float) -> str:
    body = '''

class GeneratedZScoreStrategy(Strategy):
    """Mean reversion on close: long when z<-entry_z, short when z>+entry_z."""

    def __init__(self, lookback: int = LOOKBACK, entry_z: float = ENTRY_Z):
        self.lookback = lookback
        self.entry_z = entry_z

    @property
    def name(self) -> str:
        return f"GenZScore({self.lookback},{self.entry_z})"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if len(history) < self.lookback:
            return Signal.HOLD
        closes = np.array([c.close for c in history[-self.lookback:]])
        mean = float(closes.mean())
        std = float(closes.std(ddof=1))
        if std < 1e-12:
            return Signal.HOLD
        z = (candle.close - mean) / std
        if z > self.entry_z:
            return Signal.SELL
        if z < -self.entry_z:
            return Signal.BUY
        return Signal.HOLD
'''
    body = body.replace("LOOKBACK", str(lookback)).replace("ENTRY_Z", str(entry_z))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def _render_momentum(strategy_id: str, parent_signal_id: str, lookback: int, threshold_pct: float) -> str:
    body = '''

class GeneratedMomentumStrategy(Strategy):
    """Trend follow: long if rate-of-change > +threshold, short if < -threshold."""

    def __init__(self, lookback: int = LOOKBACK, threshold_pct: float = THRESHOLD_PCT):
        self.lookback = lookback
        self.threshold_pct = threshold_pct

    @property
    def name(self) -> str:
        return f"GenMomentum({self.lookback},{self.threshold_pct})"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if len(history) < self.lookback:
            return Signal.HOLD
        past = history[-self.lookback].close
        if past <= 0:
            return Signal.HOLD
        roc_pct = (candle.close - past) / past * 100.0
        if roc_pct > self.threshold_pct:
            return Signal.BUY
        if roc_pct < -self.threshold_pct:
            return Signal.SELL
        return Signal.HOLD
'''
    body = body.replace("LOOKBACK", str(lookback)).replace("THRESHOLD_PCT", str(threshold_pct))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def _render_funding_zscore(strategy_id: str, parent_signal_id: str, lookback: int, entry_z: float) -> str:
    """v2 template: mean-revert on funding-rate z-score.

    When funding z-score is high positive, longs are overpaying → short the perp.
    When deeply negative, shorts are overpaying → long the perp. Uses Flint's
    ExecutionContext to access funding rates so the same strategy code works
    in both backtest and paper/live.
    """
    body = '''

class GeneratedFundingZScoreStrategy(Strategy):
    """Mean reversion on funding rate z-score (v2, uses ctx.get_funding_rates)."""

    def __init__(self, lookback: int = LOOKBACK, entry_z: float = ENTRY_Z):
        self.lookback = lookback
        self.entry_z = entry_z

    @property
    def name(self) -> str:
        return f"GenFundingZScore({self.lookback},{self.entry_z})"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        try:
            rates = ctx.get_funding_rates(market=candle.market, lookback=self.lookback)
        except TypeError:
            rates = ctx.get_funding_rates(candle.market, self.lookback)
        if not rates or len(rates) < self.lookback:
            return Signal.HOLD
        # rates is [(ts, rate), ...]; take the rate column
        values = np.array([float(r[1]) for r in rates])
        mean = float(values.mean())
        std = float(values.std(ddof=1)) if len(values) > 1 else 0.0
        if std < 1e-12:
            return Signal.HOLD
        z = (values[-1] - mean) / std
        if z > self.entry_z:
            return Signal.SELL
        if z < -self.entry_z:
            return Signal.BUY
        return Signal.HOLD
'''
    body = body.replace("LOOKBACK", str(lookback)).replace("ENTRY_Z", str(entry_z))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def _render_cross_sectional_funding(strategy_id: str, parent_signal_id: str,
                                     markets: list[str], lookback: int,
                                     long_k: int = 1, short_k: int = 1) -> str:
    """Cross-sectional funding carry.

    Each bar, for every market in the hard-coded universe: pull the last
    `lookback` funding rates via ctx.get_funding_rates(market, lookback) and
    average them (so the signal is a smoothed funding rate, not just the
    most-recent print). Then compute the cross-sectional median + MAD across
    the universe and a MAD-normalized z for each market. Close positions in
    markets no longer in the target long_k / short_k buckets; open new
    long positions in the bottom-k (most-negative funding) and short
    positions in the top-k (highest funding).

    Why MAD (not std) for the cross-sectional step: with 3-10 markets, std
    is dominated by tail markets; MAD is what the academic carry literature
    uses for this exact reason. It also degrades gracefully when one market
    has missing data.
    """
    markets_repr = "[" + ", ".join(f'"{m}"' for m in markets) + "]"
    body = '''

class GeneratedCrossSectionalFundingStrategy(Strategy):
    """Cross-sectional funding carry: long bottom-K MAD-z, short top-K MAD-z."""

    UNIVERSE = UNIVERSE_LIST

    def __init__(self, lookback: int = LOOKBACK, long_k: int = LONG_K, short_k: int = SHORT_K):
        self.lookback = lookback
        self.long_k = long_k
        self.short_k = short_k

    @property
    def name(self) -> str:
        return f"GenXSFunding(u={len(self.UNIVERSE)},lb={self.lookback},L{self.long_k}/S{self.short_k})"

    def reset(self) -> None:
        pass

    def _mean_funding(self, ctx, market: str):
        """Return the mean funding rate for `market` over self.lookback bars, or None."""
        try:
            rates = ctx.get_funding_rates(market=market, lookback=self.lookback)
        except TypeError:
            rates = ctx.get_funding_rates(market, self.lookback)
        if not rates or len(rates) < max(3, self.lookback // 4):
            return None
        values = [float(r[1]) for r in rates]
        return float(sum(values) / len(values))

    def _mad(self, values):
        """Median absolute deviation. Returns 0.0 for <2 values (caller checks)."""
        if len(values) < 2:
            return 0.0
        med = float(np.median(values))
        dev = [abs(v - med) for v in values]
        return float(np.median(dev))

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD

        # 1. Build per-market mean funding; skip markets with insufficient data.
        market_funding = {}
        for m in self.UNIVERSE:
            mf = self._mean_funding(ctx, m)
            if mf is not None:
                market_funding[m] = mf

        needed = self.long_k + self.short_k
        if len(market_funding) < needed:
            return Signal.HOLD  # not enough coverage this bar

        # 2. Cross-sectional MAD-z.
        values = list(market_funding.values())
        median = float(np.median(values))
        mad = self._mad(values)
        if mad < 1e-12:
            return Signal.HOLD  # degenerate cross-section
        z = {m: (f - median) / mad for m, f in market_funding.items()}

        # 3. Rank: smallest z → long bucket, largest z → short bucket.
        ranked = sorted(z.items(), key=lambda kv: kv[1])
        long_targets = {m for m, _ in ranked[: self.long_k]}
        short_targets = {m for m, _ in ranked[-self.short_k:]}
        target_markets = long_targets | short_targets

        # 4. Close any existing positions no longer in targets (cross-venue agnostic).
        try:
            open_positions = [p for p in ctx.positions]
        except Exception:
            open_positions = []
        for p in open_positions:
            pm = getattr(p, "market", None)
            if pm is None and isinstance(p, dict):
                pm = p.get("market")
            if pm and pm not in target_markets:
                try:
                    ctx.close_position(pm)
                except Exception:
                    pass

        # 5. Open target positions. Sizing: equal-weight 1/(long_k+short_k) of cash,
        # clamped so combined gross <= 90% NAV. Skip markets where we already have
        # a position (same side).
        if not hasattr(ctx, "account") or not hasattr(ctx, "market_order"):
            return Signal.HOLD
        cash = float(getattr(ctx.account, "cash", 0.0))
        if cash <= 0:
            return Signal.HOLD
        per_leg_cash = (cash * 0.9) / max(1, self.long_k + self.short_k)

        def _current_side_for(market):
            for p in open_positions:
                pm = getattr(p, "market", None) or (p.get("market") if isinstance(p, dict) else None)
                if pm == market:
                    s = getattr(p, "side", None)
                    if s is None and isinstance(p, dict):
                        s = p.get("side")
                    return str(s).lower() if s is not None else None
            return None

        for m in long_targets:
            if _current_side_for(m) == "long":
                continue
            size = per_leg_cash / float(candle.close)
            if size > 0:
                try:
                    ctx.market_order(m, Side.LONG, size)
                except Exception:
                    pass

        for m in short_targets:
            if _current_side_for(m) == "short":
                continue
            size = per_leg_cash / float(candle.close)
            if size > 0:
                try:
                    ctx.market_order(m, Side.SHORT, size)
                except Exception:
                    pass
        return Signal.HOLD
'''
    body = (body
            .replace("UNIVERSE_LIST", markets_repr)
            .replace("LOOKBACK", str(lookback))
            .replace("LONG_K", str(long_k))
            .replace("SHORT_K", str(short_k)))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def _render_bar_thrust_reversion(strategy_id: str, parent_signal_id: str,
                                  markets: list[str], z_threshold: float = 2.5,
                                  cp_high: float = 0.9, cp_low: float = 0.1,
                                  lookback: int = 720, hold_bars: int = 6) -> str:
    """Bar-internal mean reversion: fade extreme TR-z + extreme close-position.

    Per market each bar:
      tr = (high - low) / close                  # normalized true range
      mu, sd = rolling mean/std of tr over `lookback` PRIOR bars
      trz = (tr - mu) / sd
      cp = (close - low) / (high - low)         # close position in bar, [0, 1]

    Entry (only when no open position in market):
      trz > Z_THRESHOLD AND cp > CP_HIGH  →  SHORT (fade up-thrust)
      trz > Z_THRESHOLD AND cp < CP_LOW   →  LONG  (fade down-thrust)

    Exit: timed at +HOLD_BARS bars, no stop. One position per market.
    Multi-market via ctx.get_candles(market, lookback) so the strategy can
    inspect bar history for any market in the universe, not just the
    current candle's market.
    """
    markets_repr = "[" + ", ".join(f'"{m}"' for m in markets) + "]"
    body = '''

class GeneratedBarThrustReversionStrategy(Strategy):
    """Bar-internals mean reversion (TR-z + close-position thrust, timed exit)."""

    UNIVERSE = __UNIVERSE_LIST__
    Z_THRESHOLD = __Z_THRESH__
    CP_HIGH = __CP_HIGH__
    CP_LOW = __CP_LOW__
    LOOKBACK = __LOOKBACK__
    HOLD_BARS = __HOLD_BARS__

    def __init__(self):
        self._entry_bar = {}   # market -> bar_count when entered
        self._bar_count = 0

    @property
    def name(self) -> str:
        return f"GenBarThrust(u={len(self.UNIVERSE)},z={self.Z_THRESHOLD},hold={self.HOLD_BARS})"

    def reset(self) -> None:
        self._entry_bar.clear()
        self._bar_count = 0

    @staticmethod
    def _normalized_tr(c) -> float:
        if c.close <= 0:
            return 0.0
        return float((c.high - c.low) / c.close)

    @staticmethod
    def _close_position(c) -> float:
        rng = c.high - c.low
        if rng <= 1e-12:
            return 0.5
        return float((c.close - c.low) / rng)

    def _trz_for(self, market: str, ctx) -> Optional[float]:
        """TR z-score for `market` using prior LOOKBACK bars. None if insufficient."""
        bars = ctx.get_candles(market, lookback=self.LOOKBACK + 1) if hasattr(ctx, "get_candles") else []
        if len(bars) < self.LOOKBACK + 1:
            return None
        prior = bars[-(self.LOOKBACK + 1):-1]
        current = bars[-1]
        trs = [self._normalized_tr(c) for c in prior]
        if len(trs) < 2:
            return None
        mu = sum(trs) / len(trs)
        var = sum((x - mu) ** 2 for x in trs) / (len(trs) - 1)
        sd = var ** 0.5
        if sd < 1e-12:
            return None
        return (self._normalized_tr(current) - mu) / sd

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        self._bar_count += 1
        if ctx is None:
            return Signal.HOLD

        # Phase 1: timed exits (any market that hit HOLD_BARS).
        try:
            open_positions = list(ctx.positions)
        except Exception:
            open_positions = []
        for p in open_positions:
            pm = getattr(p, "market", None)
            if pm is None and isinstance(p, dict):
                pm = p.get("market")
            entered_at = self._entry_bar.get(pm)
            if entered_at is not None and (self._bar_count - entered_at) >= self.HOLD_BARS:
                try:
                    ctx.close_position(pm)
                    self._entry_bar.pop(pm, None)
                except Exception:
                    pass

        # Phase 2: entries — only on the bar's own market (multi-market handled
        # bar-by-bar by the engine; each market's bar fires this on_candle).
        market = getattr(candle, "market", None)
        if market not in self.UNIVERSE:
            return Signal.HOLD
        # Skip if we already hold a position in this market.
        for p in open_positions:
            pm = getattr(p, "market", None)
            if pm is None and isinstance(p, dict):
                pm = p.get("market")
            if pm == market:
                return Signal.HOLD

        trz = self._trz_for(market, ctx)
        if trz is None:
            return Signal.HOLD
        cp = self._close_position(candle)
        if not (trz > self.Z_THRESHOLD):
            return Signal.HOLD

        if not (hasattr(ctx, "account") and hasattr(ctx, "market_order")):
            return Signal.HOLD
        cash = float(getattr(ctx.account, "cash", 0.0))
        if cash <= 0:
            return Signal.HOLD
        # Half-cash per leg so both universe markets can hold concurrently.
        size = (cash * 0.45) / float(candle.close)
        if size <= 0:
            return Signal.HOLD

        if cp > self.CP_HIGH:
            try:
                ctx.market_order(market, Side.SHORT, size)
                self._entry_bar[market] = self._bar_count
            except Exception:
                pass
        elif cp < self.CP_LOW:
            try:
                ctx.market_order(market, Side.LONG, size)
                self._entry_bar[market] = self._bar_count
            except Exception:
                pass
        return Signal.HOLD
'''
    body = (body
            .replace("__UNIVERSE_LIST__", markets_repr)
            .replace("__Z_THRESH__", str(z_threshold))
            .replace("__CP_HIGH__", str(cp_high))
            .replace("__CP_LOW__", str(cp_low))
            .replace("__LOOKBACK__", str(lookback))
            .replace("__HOLD_BARS__", str(hold_bars)))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def _render_funding_vol_regime(strategy_id: str, parent_signal_id: str,
                                markets: list[str], short_lookback: int = 168,
                                long_lookback: int = 720, vol_quantile: float = 0.25) -> str:
    """Funding-vol regime: directional carry, gated by low-vol-of-funding.

    Per market each bar:
      1. Pull `long_lookback` funding observations.
      2. Compute a rolling std over the last `short_lookback` of those.
      3. Rank that std against all rolling stds in the long window (pct rank).
      4. If the rank is in the bottom `vol_quantile` AND mean(short funding) > 0
         → take a long; if rank low AND mean < 0 → take a short; else flat.
      5. Equal-weight across the universe.

    The mechanic is "ride the carry direction only when funding-vol is regime-
    low so the carry isn't whipsawed". Distinct from cross-sectional carry
    (rank-across-universe) and from funding mean reversion (z-score).
    """
    markets_repr = "[" + ", ".join(f'"{m}"' for m in markets) + "]"
    body = '''

class GeneratedFundingVolRegimeStrategy(Strategy):
    """Directional funding carry, gated by low funding-vol regime."""

    UNIVERSE = __UNIVERSE_LIST__
    LONG_LOOKBACK = __LONG_LB__
    SHORT_LOOKBACK = __SHORT_LB__
    VOL_QUANTILE = __VOL_Q__

    def __init__(self):
        pass

    @property
    def name(self) -> str:
        return f"GenFundingVolRegime(u={len(self.UNIVERSE)},lb={self.SHORT_LOOKBACK}/{self.LONG_LOOKBACK})"

    def reset(self) -> None:
        pass

    def _market_signal(self, ctx, market: str):
        """Return -1/0/+1 for the market this bar, or None if insufficient data."""
        try:
            rates = ctx.get_funding_rates(market=market, lookback=self.LONG_LOOKBACK)
        except TypeError:
            rates = ctx.get_funding_rates(market, self.LONG_LOOKBACK)
        if not rates or len(rates) < self.SHORT_LOOKBACK + 8:
            return None
        values = np.array([float(r[1]) for r in rates], dtype=float)

        # Build the rolling-std series over the trailing window.
        n = len(values)
        stds = []
        for i in range(self.SHORT_LOOKBACK, n + 1):
            window = values[i - self.SHORT_LOOKBACK:i]
            if window.size < 2:
                continue
            stds.append(float(window.std(ddof=1)))
        if len(stds) < 8:
            return None

        current_std = stds[-1]
        # Percentile rank of current_std among recent stds.
        rank = sum(1 for s in stds if s <= current_std) / float(len(stds))

        # Mean funding over the short window (sign = carry direction).
        short = values[-self.SHORT_LOOKBACK:]
        mean_short = float(short.mean())

        if rank > self.VOL_QUANTILE:
            return 0  # vol regime not low enough
        if mean_short > 0:
            return 1
        if mean_short < 0:
            return -1
        return 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD

        target = {}
        for m in self.UNIVERSE:
            sig = self._market_signal(ctx, m)
            if sig is not None:
                target[m] = sig

        if not target:
            return Signal.HOLD

        # Close any open position whose target signal is now 0 or absent or flipped.
        try:
            open_positions = list(ctx.positions)
        except Exception:
            open_positions = []

        def _side_of(p):
            s = getattr(p, "side", None)
            if s is None and isinstance(p, dict):
                s = p.get("side")
            return str(s).lower() if s is not None else None

        def _market_of(p):
            mm = getattr(p, "market", None)
            if mm is None and isinstance(p, dict):
                mm = p.get("market")
            return mm

        for p in open_positions:
            pm = _market_of(p)
            if pm is None:
                continue
            tgt = target.get(pm, 0)
            cur = _side_of(p)
            wants_long = tgt == 1
            wants_short = tgt == -1
            if (tgt == 0) or (wants_long and cur == "short") or (wants_short and cur == "long"):
                try:
                    ctx.close_position(pm)
                except Exception:
                    pass

        # Open targets that are non-zero and not already in the right direction.
        if not hasattr(ctx, "account") or not hasattr(ctx, "market_order"):
            return Signal.HOLD
        cash = float(getattr(ctx.account, "cash", 0.0))
        if cash <= 0:
            return Signal.HOLD
        active = [m for m, s in target.items() if s != 0]
        if not active:
            return Signal.HOLD
        per_leg_cash = (cash * 0.9) / len(active)

        for m in active:
            existing = next((p for p in open_positions if _market_of(p) == m), None)
            wants_long = target[m] == 1
            if existing is not None and _side_of(existing) == ("long" if wants_long else "short"):
                continue
            size = per_leg_cash / float(candle.close)
            if size <= 0:
                continue
            try:
                ctx.market_order(m, Side.LONG if wants_long else Side.SHORT, size)
            except Exception:
                pass
        return Signal.HOLD
'''
    body = (body
            .replace("__UNIVERSE_LIST__", markets_repr)
            .replace("__LONG_LB__", str(long_lookback))
            .replace("__SHORT_LB__", str(short_lookback))
            .replace("__VOL_Q__", str(vol_quantile)))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def _render_rsi(strategy_id: str, parent_signal_id: str, period: int, oversold: float, overbought: float) -> str:
    body = '''

class GeneratedRSIStrategy(Strategy):
    """Mean reversion via RSI: long when RSI<oversold, exit/flip when RSI>overbought."""

    def __init__(self, period: int = PERIOD, oversold: float = OVERSOLD, overbought: float = OVERBOUGHT):
        self.period = period
        self.oversold = oversold
        self.overbought = overbought

    @property
    def name(self) -> str:
        return f"GenRSI({self.period},{self.oversold}/{self.overbought})"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if len(history) < self.period + 1:
            return Signal.HOLD
        closes = np.array([c.close for c in history[-(self.period + 1):]] + [candle.close])
        deltas = np.diff(closes)
        gains = np.where(deltas > 0, deltas, 0.0)
        losses = np.where(deltas < 0, -deltas, 0.0)
        avg_gain = float(gains[-self.period:].mean())
        avg_loss = float(losses[-self.period:].mean())
        if avg_loss < 1e-12:
            rsi = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi = 100.0 - (100.0 / (1.0 + rs))
        if rsi < self.oversold:
            return Signal.BUY
        if rsi > self.overbought:
            return Signal.SELL
        return Signal.HOLD
'''
    body = (body
            .replace("PERIOD", str(period))
            .replace("OVERSOLD", str(oversold))
            .replace("OVERBOUGHT", str(overbought)))
    return _HEADER.format(strategy_id=strategy_id, parent_signal_id=parent_signal_id) + body


def generate_strategy_code(strategy_artifact: dict, output_dir: Path) -> Path:
    """Render a Flint-runnable strategy file from a Kubera artifact dict.

    Required keys:
      strategy_id, parent_signal_id, asset_class, signal_construction.formula,
      signal_construction.lookback_window
    Optional:
      risk_profile.max_position_pct_nav (currently unused by templates; reserved
      for a future risk-aware emit path)

    Raises:
      UnsupportedSignalError if asset_class != "solana_perps" (Flint is Solana-only)
        or if the formula doesn't match any known pattern.
      ValueError if required keys are missing.

    Returns the path to the .py file. The file is also AST-validated against
    Flint's loader before return; if validation fails, raises RuntimeError
    (indicates a template bug, not a user-input bug).
    """
    # ---- 1. Type + required-field checks ----
    if not isinstance(strategy_artifact, dict):
        raise ValueError(
            f"strategy_artifact must be a dict, got {type(strategy_artifact).__name__}. "
            f"Hint: this should be a merged dict combining signal fields "
            f"(asset_class, universe, signal_construction) with strategy fields "
            f"(strategy_id, parent_signal_id). The mock strategy.json files on disk "
            f"only contain the strategy fields — you need to merge with the parent "
            f"signal's signal.json before passing here."
        )
    if not isinstance(output_dir, Path):
        raise ValueError(f"output_dir must be a pathlib.Path, got {type(output_dir).__name__}")
    try:
        strategy_id = strategy_artifact["strategy_id"]
        parent_signal_id = strategy_artifact["parent_signal_id"]
        asset_class = strategy_artifact["asset_class"]
        sc = strategy_artifact["signal_construction"]
        formula = sc["formula"]
        lookback_window = sc.get("lookback_window", "30d")
        universe = strategy_artifact.get("universe", {})
    except KeyError as e:
        raise ValueError(
            f"strategy_artifact missing required key: {e}. "
            f"Required: strategy_id, parent_signal_id, asset_class, "
            f"signal_construction.formula, signal_construction.lookback_window."
        ) from e
    if not isinstance(formula, str) or not formula.strip():
        raise ValueError(
            f"signal_construction.formula must be a non-empty string, got {formula!r}"
        )

    # ---- 2. Asset-class gate ----
    # Flint trades any perp with a Pyth price feed — SOL, BTC, ETH, ARB, SUI, DOGE,
    # AVAX, LINK, OP, INJ, TIA, SEI, WIF, JUP, RENDER, BNB, XRP, etc. — across
    # Drift / Hyperliquid / CCXT venues. The real gate is "can we resolve the
    # universe to a tradable perp?", not the asset_class label on the signal.
    # The only hard reject is us_equities because Flint doesn't trade equities.
    if asset_class == "us_equities":
        raise UnsupportedSignalError(
            f"Flint doesn't trade equities; asset_class={asset_class!r} needs a "
            f"QuantConnect bridge (not implemented). Route equities signals elsewhere."
        )
    # Any other asset_class (solana_perps, crypto_perps, etc.) — let the market
    # parser in run_backtest decide based on universe.specification.

    # ---- 3. Formula → template ----
    pattern = classify_formula(formula)
    if pattern is None:
        raise UnsupportedSignalError(
            f"Could not classify formula into a known template "
            f"(zscore / funding_zscore / cross_sectional_funding / funding_vol_regime / "
            f"bar_thrust_reversion / momentum / rsi). Formula: {formula!r}"
        )

    bars = _parse_lookback_to_bars(lookback_window)

    if pattern == "bar_thrust_reversion":
        # Bar-internals + close-position-thrust mean reversion. Universe parsed
        # the same way as the other multi-market templates (single-market is OK,
        # the strategy just operates on one entry per market). Defaults match
        # the canonical formula sig_sel3ncp1hxgf submitted on 2026-04-19.
        universe_spec = universe.get("specification", "") if isinstance(universe, dict) else str(universe)
        markets = _parse_markets_from_universe(universe_spec)
        code = _render_bar_thrust_reversion(
            strategy_id, parent_signal_id, markets=markets,
            z_threshold=2.5, cp_high=0.9, cp_low=0.1,
            lookback=720, hold_bars=6,
        )
    elif pattern == "zscore":
        code = _render_zscore(strategy_id, parent_signal_id, lookback=bars, entry_z=2.0)
    elif pattern == "funding_zscore":
        # Funding has far fewer samples than price (1 per hour on Hyperliquid).
        # Clamp lookback to a meaningful-but-not-giant window.
        funding_lookback = min(bars, 720)  # ≤ 30 days of hourly funding
        code = _render_funding_zscore(strategy_id, parent_signal_id,
                                       lookback=funding_lookback, entry_z=2.0)
    elif pattern == "funding_vol_regime":
        # Multi-market funding-vol-regime template. Universe parsed the same
        # way as cross_sectional_funding. Single-market is technically OK
        # (would just put 100% on one leg) but the mechanic is meant for a
        # universe so we require ≥1 and don't gate on >1.
        universe_spec = universe.get("specification", "") if isinstance(universe, dict) else str(universe)
        markets = _parse_markets_from_universe(universe_spec)
        # Defaults match the canonical formula a researcher submitted on
        # 2026-04-19: 7d short window for std/mean, 30d long window for the
        # rank, bottom quartile as the low-vol gate. Everything in HOURS.
        code = _render_funding_vol_regime(
            strategy_id, parent_signal_id, markets=markets,
            short_lookback=168, long_lookback=720, vol_quantile=0.25,
        )
    elif pattern == "cross_sectional_funding":
        # Cross-sectional funding carry requires a multi-market universe.
        # The template hard-codes the universe at generation time so the
        # strategy doesn't need to re-parse the universe string at runtime.
        universe_spec = universe.get("specification", "") if isinstance(universe, dict) else str(universe)
        markets = _parse_markets_from_universe(universe_spec)
        if len(markets) < 2:
            raise UnsupportedSignalError(
                f"cross_sectional_funding needs ≥2 markets in universe; "
                f"got {markets!r} from universe={universe_spec!r}. "
                f"Single-market formula? Use plain funding_zscore instead."
            )
        funding_lookback = min(bars, 720)
        # Rank-k sizing: conservative default for a small universe. 2-market
        # universe → long 1 / short 1; larger universes → long/short one on
        # each end. Researchers can override via strategy-artifact hints
        # later; not wired yet.
        k = 1
        code = _render_cross_sectional_funding(
            strategy_id, parent_signal_id, markets=markets,
            lookback=funding_lookback, long_k=k, short_k=k,
        )
    elif pattern == "momentum":
        code = _render_momentum(strategy_id, parent_signal_id, lookback=bars, threshold_pct=5.0)
    elif pattern == "rsi":
        # RSI is special: lookback in the formula usually means RSI period, not a bar window.
        period = min(bars, 50)  # clamp; common RSI periods are 7-30
        code = _render_rsi(strategy_id, parent_signal_id, period=period, oversold=30.0, overbought=70.0)
    else:  # pragma: no cover — classify_formula contract guarantees this is unreachable
        raise UnsupportedSignalError(f"Internal: unhandled pattern {pattern!r}")

    # ---- 4. Self-check via Flint's validator ----
    # Imported locally to avoid making flint a hard import-time dep of this module.
    from flint.strategy.loader import validate_strategy_code
    result = validate_strategy_code(code)
    if not result["valid"]:
        raise RuntimeError(
            f"Generated strategy failed Flint loader validation: {result['error']}\n"
            f"This is a template bug; report the artifact: strategy_id={strategy_id}"
        )

    # ---- 5. Write to disk ----
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / "strategy.py"
    out_path.write_text(code)
    return out_path


# ---------------------------------------------------------------------------
# run_backtest
# ---------------------------------------------------------------------------

# Default fee + slippage assumptions — overridable via config dict.
_DEFAULT_FEE_RATE = 0.0005       # 5 bps — conservative perp taker fee (Drift 5bps, Hyperliquid 2-4bps)
_DEFAULT_SLIPPAGE_MODEL = "FillPipeline (latency + impact + partial)"
_MIN_OOS_OBSERVATIONS = 60       # Kubera strategy.schema.json hard floor


def _parse_market_from_universe(universe: str) -> str:
    """Extract the first XXX-PERP from a universe specification.

    Examples:
      "SOL-PERP, ETH-PERP on Drift" -> "SOL-PERP"
      "SOL-PERP on Drift"           -> "SOL-PERP"

    Raises ValueError if no market found.
    """
    m = re.search(r"\b([A-Z0-9]+-PERP)\b", universe or "")
    if not m:
        raise ValueError(f"Could not parse a XXX-PERP market from universe={universe!r}")
    return m.group(1)


def _parse_markets_from_universe(universe: str) -> list[str]:
    """Extract ALL XXX-PERP markets from a universe specification, in order.

    Examples:
      "SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid" -> ["SOL-PERP", "BTC-PERP", "ETH-PERP"]
      "SOL-PERP on Drift"                           -> ["SOL-PERP"]

    Deduplicates while preserving order. Raises ValueError if no market found.
    """
    matches = re.findall(r"\b([A-Z0-9]+-PERP)\b", universe or "")
    if not matches:
        raise ValueError(f"Could not parse any XXX-PERP market from universe={universe!r}")
    seen: set[str] = set()
    out: list[str] = []
    for m in matches:
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out


def _date_to_ts(date_str: str) -> int:
    return int(datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())


# Pyth Benchmarks API caps each response at 365 days. Chunk requests above this.
_PYTH_MAX_WINDOW_S = 365 * 86400


def _read_candles(conn: Any, market: str, resolution_s: int,
                  start_ts: int, end_ts: int) -> list:
    """Read candles for (market, resolution) in [start_ts, end_ts] from a
    read-only DuckDB connection. No download fallback — see run_backtest
    docstring for the rationale.

    Returns `List[Candle]` ordered by ts ascending. Empty list if the range
    has no data (caller must surface that as a pre-cache error, typically
    via the _MIN_OOS_OBSERVATIONS gate).
    """
    from flint.models import Candle
    rows = conn.execute(
        "SELECT market, resolution_s, ts, open, high, low, close, volume, venue "
        "FROM candles WHERE market = ? AND resolution_s = ? AND ts >= ? AND ts <= ? "
        "ORDER BY ts",
        [market, resolution_s, start_ts, end_ts],
    ).fetchall()
    return [
        Candle(
            market=r[0], resolution_s=int(r[1]), ts=int(r[2]),
            open=float(r[3]), high=float(r[4]), low=float(r[5]),
            close=float(r[6]), volume=float(r[7]),
            venue=(r[8] or "pyth"),
        )
        for r in rows
    ]


def _read_funding_rates(conn: Any, venue: str, market: str,
                         start_ts: int, end_ts: int) -> list:
    """Read venue-specific funding rates from a read-only DuckDB connection.

    Returns `List[FundingRate]` that BacktestEngine understands. Empty list
    if no coverage in the window — engine silently applies no funding, which
    is the honest outcome.
    """
    from flint.models import FundingRate
    rows = conn.execute(
        "SELECT venue, market, ts, rate_hourly, mark_price, index_price "
        "FROM venue_funding_rates WHERE venue = ? AND market = ? AND ts >= ? AND ts <= ? "
        "ORDER BY ts",
        [venue, market, start_ts, end_ts],
    ).fetchall()
    return [
        FundingRate(
            market=r[1], ts=int(r[2]), rate=float(r[3]),
            oracle_price=float(r[5] or 0.0),
            mark_price=float(r[4] or 0.0),
            source=r[0],
        )
        for r in rows
    ]


def run_backtest(strategy_path: Path, config: dict) -> dict:
    """Run a Flint backtest on the given strategy file and return Kubera-shaped metrics.

    Required config keys:
      start_date (YYYY-MM-DD), end_date (YYYY-MM-DD), initial_capital (float), universe (str)
    Optional:
      store_path (str)         -- override Flint DuckDB location (default: ./data/flint.duckdb)
      resolution_s (int)       -- candle width (default 3600 = 1h)
      fee_rate (float)         -- default 0.0005 (5 bps)
      slippage_model (str)     -- recorded in output (default FillPipeline description)
      raw_output_dir (str)     -- where to drop the raw_flint_output_path JSON (default: tempfile)

    Returns a dict matching FLINT_INTEGRATION_BRIEF.md section 2 exactly.

    Raises:
      ValueError if config is missing required keys, market unparseable,
        or the requested OOS window has < 60 observations.
      RuntimeError if Flint's BacktestEngine raises.
    """
    # ---- 1. Type + config sanity ----
    if not isinstance(strategy_path, Path):
        raise ValueError(f"strategy_path must be a pathlib.Path, got {type(strategy_path).__name__}")
    if not strategy_path.exists():
        raise ValueError(f"strategy_path does not exist: {strategy_path}")
    if not isinstance(config, dict):
        raise ValueError(f"config must be a dict, got {type(config).__name__}")
    try:
        start_date = config["start_date"]
        end_date = config["end_date"]
        initial_capital_raw = config["initial_capital"]
        universe = config["universe"]
    except KeyError as e:
        raise ValueError(
            f"config missing required key: {e}. "
            f"Required: start_date (YYYY-MM-DD str), end_date (YYYY-MM-DD str), "
            f"initial_capital (number), universe (str like 'SOL-PERP on Drift')."
        ) from e
    if not isinstance(universe, str):
        raise ValueError(
            f"config['universe'] must be a string like 'SOL-PERP' or 'SOL-PERP on Drift', "
            f"got {type(universe).__name__}: {universe!r}. "
            f"If you have a list of markets, pass the first one as a string."
        )
    if not isinstance(start_date, str) or not isinstance(end_date, str):
        raise ValueError(
            f"config['start_date'] and config['end_date'] must be YYYY-MM-DD strings; "
            f"got start_date={type(start_date).__name__}, end_date={type(end_date).__name__}"
        )
    try:
        initial_capital = float(initial_capital_raw)
    except (TypeError, ValueError) as e:
        raise ValueError(
            f"config['initial_capital'] must be a number, got {initial_capital_raw!r}"
        ) from e
    if initial_capital <= 0:
        raise ValueError(f"config['initial_capital'] must be positive, got {initial_capital}")
    try:
        start_ts = _date_to_ts(start_date)
        end_ts = _date_to_ts(end_date)
    except ValueError as e:
        raise ValueError(f"Invalid date format (expected YYYY-MM-DD): {e}") from e
    if end_ts <= start_ts:
        raise ValueError(f"end_date ({end_date}) must be after start_date ({start_date})")

    # Phase 3 Blocker 3: universe may list multiple markets for cross-sectional
    # strategies (e.g. "SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid"). If so we
    # pass BacktestEngine.run() a Dict[str, List[Candle]] and concatenate
    # funding across markets; the engine picks the longest stream as primary
    # and exposes the rest via ctx.set_market_histories per bar.
    markets = _parse_markets_from_universe(universe)
    primary_market = markets[0]
    resolution_s = int(config.get("resolution_s", 3600))
    fee_rate = float(config.get("fee_rate", _DEFAULT_FEE_RATE))
    slippage_model = config.get("slippage_model", _DEFAULT_SLIPPAGE_MODEL)

    # ---- 2. Load candles (per market) + funding (concatenated) ----
    # DuckDB takes an EXCLUSIVE file lock even for read_only=True opens, so
    # we cannot coexist with `flint serve` (which holds a writer on the same
    # file) by simply passing `read_only=True`. The portable fix is to
    # snapshot-copy the DB + its WAL to a tmp file and read from there.
    # Cost: one ~16MB file copy per backtest; Phase 3 does 1-3 per hour so
    # this is negligible. Consequence: no download-on-miss fallback — data
    # must be pre-cached via scripts/download_*.py. A miss surfaces as the
    # _MIN_OOS_OBSERVATIONS error below, which is the intended loud failure.
    import duckdb
    import os as _os
    import shutil as _shutil
    import tempfile as _tempfile
    store_path = config.get("store_path", "./data/flint.duckdb")
    funding_venue = config.get("funding_venue", "hyperliquid")
    candles_by_market: dict[str, list] = {}
    funding_rates_list: list | None = None

    if not _os.path.exists(store_path):
        raise RuntimeError(
            f"Flint store not found at {store_path}. Pre-cache required — run "
            f"scripts/download_sol_perp_pyth.py and scripts/download_funding_hyperliquid.py."
        )
    # Snapshot to a process-exclusive tmp DB so concurrent `flint serve` stays untouched.
    _snap_fd, _snap_path = _tempfile.mkstemp(suffix=".duckdb", prefix="flint_bt_snap_")
    _os.close(_snap_fd)
    _snap_wal = _snap_path + ".wal"
    try:
        _shutil.copy2(store_path, _snap_path)
        # Include WAL if present — otherwise we'd miss recently-committed rows
        # that DuckDB holds in the write-ahead log until the next checkpoint.
        _src_wal = store_path + ".wal"
        if _os.path.exists(_src_wal):
            _shutil.copy2(_src_wal, _snap_wal)

        conn = duckdb.connect(_snap_path)
        try:
            for m in markets:
                candles_by_market[m] = _read_candles(conn, m, resolution_s, start_ts, end_ts)
            if config.get("include_funding", False):
                funding_rates_list = []
                for m in markets:
                    funding_rates_list.extend(
                        _read_funding_rates(conn, funding_venue, m, start_ts, end_ts)
                    )
        finally:
            conn.close()
    finally:
        for _p in (_snap_path, _snap_wal):
            try:
                if _os.path.exists(_p):
                    _os.unlink(_p)
            except Exception:
                pass

    # The OOS-observations floor applies to the primary market's candle stream.
    # Secondary markets with less coverage don't fail the backtest — the engine
    # just exposes a shorter history to the strategy when asked.
    primary_candles = candles_by_market[primary_market]
    if len(primary_candles) < _MIN_OOS_OBSERVATIONS:
        raise ValueError(
            f"OOS window too short: got {len(primary_candles)} candles in [{config['start_date']}, "
            f"{config['end_date']}] for {primary_market}@{resolution_s}s; need "
            f">={_MIN_OOS_OBSERVATIONS} to satisfy strategy.schema.json oos_observations."
        )

    # ---- 3. Load strategy + run backtest ----
    from flint.strategy.loader import load_user_strategy
    strategy = load_user_strategy(strategy_path.read_text())

    from flint.backtest.engine import BacktestEngine
    from flint.analytics.metrics import compute_metrics
    engine = BacktestEngine(strategy, initial_capital=initial_capital, fee_rate=fee_rate,
                            funding_rates=funding_rates_list)
    # Single-market: pass a plain list for backwards compat with the v1 engine
    # code path. Multi-market: pass the dict and let the engine split primary
    # vs. extra internally.
    if len(markets) == 1:
        bt_result = engine.run(primary_candles)
    else:
        bt_result = engine.run(candles_by_market)
    metrics = compute_metrics(bt_result, initial_capital=initial_capital,
                              periods_per_year=365.25 * 24 * 3600 / resolution_s)

    # ---- 4. Persist raw Flint output for debugging ----
    raw_output_dir = Path(config.get("raw_output_dir", Path("/tmp") / f"flint_bt_{int(time.time())}"))
    raw_output_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_output_dir / f"backtest_raw_{int(time.time())}.json"
    raw_payload = {
        "total_pnl": bt_result.total_pnl,
        "win_rate": bt_result.win_rate,
        "max_drawdown": bt_result.max_drawdown,
        "sharpe_ratio": bt_result.sharpe_ratio,
        "total_trades": bt_result.total_trades,
        "winning_trades": bt_result.winning_trades,
        "losing_trades": bt_result.losing_trades,
        "total_fees": bt_result.total_fees,
        "funding_paid": bt_result.funding_paid,
        "equity_curve_len": len(bt_result.equity_curve),
        "warnings": bt_result.strategy_warnings,
        "metrics_extended": {
            "sortino_ratio": metrics.sortino_ratio,
            "calmar_ratio": metrics.calmar_ratio,
            "turnover_annualized": metrics.turnover_annualized,
            "annualized_return_pct": metrics.annualized_return_pct,
            "annualized_volatility_pct": metrics.annualized_volatility_pct,
            "profit_factor": metrics.profit_factor,
        },
    }
    raw_path.write_text(json.dumps(raw_payload, indent=2, default=str))

    # ---- 5. Normalize to Kubera shape (brief section 2 verbatim) ----
    period_start = datetime.fromtimestamp(primary_candles[0].ts, tz=timezone.utc).strftime("%Y-%m-%d")
    period_end = datetime.fromtimestamp(primary_candles[-1].ts, tz=timezone.utc).strftime("%Y-%m-%d")

    return {
        "oos_sharpe": float(bt_result.sharpe_ratio),
        # Walk-forward intentionally None for POC. Computing it requires emitting
        # parameters() on the generated strategy and running run_walk_forward.
        # Promotion rule min_walk_forward_sharpe will need a default tweak or this
        # field needs to be filled in a follow-up.
        "walk_forward_sharpe": None,
        "max_drawdown_pct": -float(bt_result.max_drawdown) * 100.0,  # brief: negative number
        "turnover_annualized": float(metrics.turnover_annualized),
        "total_return_pct": float(metrics.total_return_pct),
        "trades_count": int(bt_result.total_trades),
        # Needs Kubera's live PnL series to compute; bridge has no access. Caller may patch in.
        "correlation_to_live_book": None,
        "oos_period": {"start": period_start, "end": period_end},
        "transaction_costs_bps": float(fee_rate * 10_000),
        "slippage_model": slippage_model,
        "raw_flint_output_path": str(raw_path),
    }


# ---------------------------------------------------------------------------
# Paper trading
# ---------------------------------------------------------------------------

_DEFAULT_FLINT_API_BASE = "http://127.0.0.1:8000"


def _http_post_json(url: str, payload: dict, timeout: int = 120) -> dict:
    """Minimal JSON POST. Raises RuntimeError with a useful message on failure."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace") if e.fp else ""
        raise RuntimeError(f"HTTP {e.code} from {url}: {body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Cannot reach {url}: {e.reason}. Is `flint serve` running?") from e


def _http_get_json(url: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} from {url}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Cannot reach {url}: {e.reason}. Is `flint serve` running?") from e


def start_paper(strategy_path: Path, config: dict) -> str:
    """Start a Flint paper session and return its session_id.

    Required config keys:
      initial_capital (float)
      max_position_size (float, 0-1) — interpreted as fraction of NAV
      venues (list[str]) — must contain exactly one entry for POC
      kill_switch_pct (float, 0-1) — peak-to-trough drawdown that halts the strategy
      market (str) — e.g. "SOL-PERP"
    Optional:
      flint_api_base (str) — default http://127.0.0.1:8000
      resolution_s (int) — default 3600

    Side effect: POSTs the strategy code to flint serve. Caller must persist
    the returned session_id to strategies.venue_paper_id IMMEDIATELY (see brief
    §"Failure modes": orphan paper strategies).

    Raises RuntimeError if flint serve unreachable or the request fails.
    """
    if not isinstance(strategy_path, Path):
        raise ValueError(f"strategy_path must be a pathlib.Path, got {type(strategy_path).__name__}")
    if not strategy_path.exists():
        raise ValueError(f"strategy_path does not exist: {strategy_path}")
    if not isinstance(config, dict):
        raise ValueError(f"config must be a dict, got {type(config).__name__}")
    try:
        initial_capital = float(config["initial_capital"])
        max_position_size = float(config["max_position_size"])
        venues = config["venues"]
        kill_switch_pct = float(config["kill_switch_pct"])
        market = config["market"]
    except KeyError as e:
        raise ValueError(
            f"config missing required key: {e}. "
            f"Required: initial_capital (number), max_position_size (0-1), "
            f"venues (list[str] with exactly one entry), kill_switch_pct (0-1), market (str)."
        ) from e
    except (TypeError, ValueError) as e:
        raise ValueError(f"config has wrong-typed value: {e}") from e

    if not isinstance(venues, list) or len(venues) != 1:
        raise ValueError(f"start_paper supports exactly one venue per session; got venues={venues!r}")
    if not isinstance(venues[0], str):
        raise ValueError(f"venues[0] must be a string, got {type(venues[0]).__name__}")
    if not isinstance(market, str) or not market.strip():
        raise ValueError(f"config['market'] must be a non-empty string, got {market!r}")
    if not (0.0 < kill_switch_pct <= 1.0):
        raise ValueError(f"kill_switch_pct must be in (0, 1], got {kill_switch_pct}")
    if not (0.0 < max_position_size <= 1.0):
        raise ValueError(f"max_position_size must be in (0, 1], got {max_position_size}")
    if initial_capital <= 0:
        raise ValueError(f"initial_capital must be positive, got {initial_capital}")
    venue = venues[0]

    code = strategy_path.read_text()
    api_base = config.get("flint_api_base", _DEFAULT_FLINT_API_BASE)
    resolution_s = int(config.get("resolution_s", 3600))

    body = {
        "code": code,
        "strategy": "custom",  # ignored when code is set; required by the Pydantic model
        "market": market,
        "resolution_s": resolution_s,
        "initial_capital": initial_capital,
        "venue": venue,
        "params": {},
        "risk_config": {
            "max_drawdown_pct": kill_switch_pct,
            "max_position_pct": max_position_size,
            # Daily loss limit defaults inside Flint; expose if needed later.
        },
    }

    response = _http_post_json(f"{api_base}/api/v1/paper/start", body)
    sid = response.get("session_id")
    if not sid:
        raise RuntimeError(f"Flint /paper/start returned no session_id: {response}")
    return sid


def list_flint_paper_session_ids(api_base: str = _DEFAULT_FLINT_API_BASE) -> Optional[set[str]]:
    """List all paper session_ids Flint currently knows about.

    Used by the scheduler at startup to detect orphans (Flint sessions with no
    matching venue_paper_id in the Kubera ledger).

    Returns:
      set[str] — session_ids currently tracked by Flint (possibly empty).
      None    — Flint was unreachable. Caller should not treat this as "no
                orphans to reconcile" — it's "we don't know yet."
    """
    try:
        response = _http_get_json(f"{api_base}/api/v1/paper/sessions")
    except RuntimeError:
        return None
    sessions = response.get("sessions", [])
    return {s["session_id"] for s in sessions if "session_id" in s}


def stop_flint_paper(session_id: str, api_base: str = _DEFAULT_FLINT_API_BASE, kill: bool = False) -> bool:
    """Stop or kill a Flint paper session. kill=True closes positions first."""
    endpoint = "kill" if kill else "stop"
    try:
        response = _http_post_json(f"{api_base}/api/v1/paper/{endpoint}", {"session_id": session_id})
    except RuntimeError:
        return False
    return bool(response.get("stopped") or response.get("killed"))


_DEFAULT_FLINT_STORE_PATH = "./data/flint.duckdb"


def poll_paper_fills(venue_paper_id: str, since: datetime, store_path: str = _DEFAULT_FLINT_STORE_PATH) -> list[dict]:
    """Return Kubera-shaped fills closed strictly after `since`.

    Reads Flint's paper_trades table directly via PaperSessionStore. Each row
    represents a closed round-trip; we map the closing fill (exit_price, exit_ts)
    into a Kubera paper_fills row.

    Excludes is_replay=True rows (those are the 7-day pre-live backtest, not
    actual paper fills).

    Returns [] when no new trades — not an error.

    Caller MUST persist max(filled_at) from the returned list back to its
    "last polled" cursor. Using `datetime.now()` as the next `since` will lose
    fills that arrived between the previous poll and now.
    """
    from flint.store import FlintStore
    from flint.paper.session_store import PaperSessionStore

    if since.tzinfo is None:
        # Defensive: Kubera stores ISO timestamps with 'Z'; fromisoformat may
        # return naive. Treat naive as UTC.
        since = since.replace(tzinfo=timezone.utc)
    since_ts = int(since.timestamp())

    store = FlintStore(store_path)
    try:
        ss = PaperSessionStore(store)
        all_trades = ss.get_trades(venue_paper_id)
    finally:
        store.close()

    out: list[dict] = []
    for t in all_trades:
        if t.get("is_replay"):
            continue
        exit_ts = int(t.get("exit_ts") or 0)
        if exit_ts <= since_ts:
            continue
        out.append({
            "instrument": t["market"],
            "side": t["side"],  # "long" or "short" — matches Kubera schema
            "size": float(t["size"]),
            "fill_price": float(t["exit_price"]),
            "filled_at": datetime.fromtimestamp(exit_ts, tz=timezone.utc).isoformat(),
            "pnl_contribution_usd": float(t.get("pnl", 0.0)),
        })
    return out


# ---------------------------------------------------------------------------
# Live (scaffold)
# ---------------------------------------------------------------------------

def poll_live_fills(venue_live_id: str, since: datetime, store_path: str = _DEFAULT_FLINT_STORE_PATH) -> list[dict]:
    """Same shape as poll_paper_fills, but reads Flint's live_fills table.

    Works today because Flint's live execution contexts (LiveDriftContext etc.)
    persist fills to live_fills regardless of who hosts the tick loop. So even
    though deploy_live is a stub, this function is real and ready.

    Returns Kubera-shaped fills with pnl_contribution_usd = 0 — live fills are
    individual buy/sell legs, not closed round-trips, so per-fill PnL isn't
    meaningful without position-level reconciliation. PnL aggregation happens
    upstream in scheduler.tick_paper_trading via equity-curve diffs.
    """
    from flint.store import FlintStore

    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    since_ts = int(since.timestamp())

    store = FlintStore(store_path)
    try:
        with store._lock:
            rows = store._conn.execute(
                "SELECT ts, market, side, size, price FROM live_fills "
                "WHERE session_id = ? AND ts > ? ORDER BY ts",
                [venue_live_id, since_ts],
            ).fetchall()
    finally:
        store.close()

    return [
        {
            "instrument": r[1],
            "side": r[2],
            "size": float(r[3]),
            "fill_price": float(r[4]),
            "filled_at": datetime.fromtimestamp(int(r[0]), tz=timezone.utc).isoformat(),
            "pnl_contribution_usd": 0.0,  # see docstring
        }
        for r in rows
    ]


def deploy_live(strategy_path: Path, config: dict) -> str:
    """Scaffold only.

    Flint provides live execution primitives (LiveDriftContext,
    LiveHyperliquidContext, LiveCCXTContext, LiveJupiterContext, MultiVenueLiveContext)
    and persistence schema (live_sessions, live_fills, live_equity_history),
    but does NOT provide a long-lived LiveTradingEngine analog of
    PaperTradingEngine. flint serve mounts paper_engine on app.state and
    deliberately marks any prior live_sessions as 'interrupted' on startup.
    There is no POST /api/v1/live/start endpoint.

    To make this real, one of:
      (a) Flint upstream ships a LiveTradingEngine + REST endpoints (preferred)
      (b) Kubera hosts the asyncio tick loop in a sidecar/subprocess. Heavier
          lift; per FLINT_INTEGRATION_BRIEF.md Things-not-to-do, deferred.

    When (a) lands, replace this stub with the same shape as start_paper.
    Until then, write venue_live_id with whatever your live host returns.
    """
    raise NotImplementedError(
        "deploy_live: awaiting Flint LiveTradingEngine analog of PaperTradingEngine + "
        "POST /api/v1/live/start. Live execution primitives (LiveDriftContext etc.) "
        "exist; no session orchestrator. See bridge docstring for unblock options."
    )
