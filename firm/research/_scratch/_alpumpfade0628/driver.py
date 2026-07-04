"""Drive the 8 pre-registered AVAX pump-fade variants through the bridge (IS window).
Selection on IS-half only. Then confirm best on full + OOS-half."""
import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

HERE = Path("firm/research/_scratch/_alpumpfade0628")

TEMPLATE = '''from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxOverreactionFade(Strategy):
    """Fade AVAX 48-72h price overextensions; exit on z-decay (hysteresis)."""

    def __init__(self, lookback: int = {lookback}, entry_z: float = {entry_z},
                 exit_z: float = 0.5, alloc: float = 0.5, short_only: bool = {short_only}):
        self.lookback = lookback
        self.entry_z = entry_z
        self.exit_z = exit_z
        self.alloc = alloc
        self.short_only = short_only

    @property
    def name(self) -> str:
        m = "S" if self.short_only else "LS"
        return f"AvaxOverreactionFade({{m}},lb{{self.lookback}}h,z{{self.entry_z}})"

    def reset(self) -> None:
        pass

    def _cur_side(self, ctx, market):
        for p in ctx.positions:
            mkt = p.get("market") if isinstance(p, dict) else getattr(p, "market", None)
            if mkt != market:
                continue
            side = p.get("side") if isinstance(p, dict) else getattr(p, "side", None)
            return 1 if "long" in str(side).lower() else -1
        return 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        if len(history) < self.lookback + 1:
            return Signal.HOLD

        closes = [c.close for c in history[-self.lookback:]]
        n = len(closes)
        mean = sum(closes) / n
        var = sum((x - mean) ** 2 for x in closes) / n
        std = var ** 0.5
        if std <= 0:
            return Signal.HOLD
        z = (candle.close - mean) / std

        cur = self._cur_side(ctx, candle.market)

        if self.short_only:
            if z >= self.entry_z:
                target = -1
            elif z <= self.exit_z:
                target = 0
            else:
                target = cur
        else:
            if z >= self.entry_z:
                target = -1
            elif z <= -self.entry_z:
                target = 1
            elif abs(z) <= self.exit_z:
                target = 0
            else:
                target = cur

        if target == cur:
            return Signal.HOLD
        if cur != 0:
            ctx.close_position(candle.market)
        if target != 0:
            size = (ctx.account.cash * self.alloc) / candle.close
            if size > 0:
                ctx.market_order(candle.market, Side.LONG if target > 0 else Side.SHORT, size)
        return Signal.HOLD
'''

BASE = {
    "initial_capital": 10_000.0,
    "universe": "AVAX-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "include_funding": True,
}

def run(lookback, entry_z, short_only, start, end, tag):
    code = TEMPLATE.format(lookback=lookback, entry_z=entry_z, short_only=short_only)
    p = HERE / f"strat_{tag}.py"
    p.write_text(code)
    cfg = dict(BASE, start_date=start, end_date=end,
               raw_output_dir=str(HERE / f"raw_{tag}"))
    r = run_backtest(p, cfg)
    return r

IS = ("2023-11-01", "2025-01-15")
results = []
for short_only in (False, True):
    for lookback in (48, 72):
        for entry_z in (2.0, 2.5):
            tag = f"{'S' if short_only else 'LS'}_{lookback}_{entry_z}"
            try:
                r = run(lookback, entry_z, short_only, IS[0], IS[1], tag)
                results.append((tag, r["oos_sharpe"], r["trades_count"], r["turnover_annualized"]))
                print(f"{tag:14s} IS_sharpe={r['oos_sharpe']:+.3f} trades={r['trades_count']:4d} turn={r['turnover_annualized']:.0f}")
            except Exception as e:
                print(f"{tag:14s} ERROR {e}")

results.sort(key=lambda x: x[1], reverse=True)
print("\nBest by IS:", results[0] if results else None)
(HERE / "is_grid.json").write_text(json.dumps(results, indent=2))
