TEMPLATE = '''from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class WifMidweekCalendar(Strategy):
    """WIF midweek meme calendar: long {LD}, short {SD}, daily 00:00 UTC."""
    EXEC_MARKET = "WIF-PERP"
    LONG_DAYS = frozenset(LONGSET)
    SHORT_DAYS = frozenset(SHORTSET)
    def __init__(self, entry_hour: int = 0, gross_frac: float = 0.5):
        self.entry_hour = entry_hour
        self.gross_frac = gross_frac
        self._pos = 0
    @property
    def name(self) -> str:
        return f"WifMidweekCalendar(L={LD};S={SD};gf{{self.gross_frac:.2f}})"
    def reset(self) -> None:
        self._pos = 0
    @staticmethod
    def _weekday(ts: int) -> int:
        return (ts // 86400 + 3) % 7
    @staticmethod
    def _hour(ts: int) -> int:
        return (ts // 3600) % 24
    def _desired(self, ts: int) -> int:
        wd = self._weekday(ts)
        if wd in self.LONG_DAYS: return 1
        if wd in self.SHORT_DAYS: return -1
        return 0
    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None: return Signal.HOLD
        ts = candle.ts
        if self._hour(ts) != self.entry_hour: return Signal.HOLD
        desired = self._desired(ts)
        if desired == self._pos: return Signal.HOLD
        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET); self._pos = 0
        if desired != 0:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    side = Side.LONG if desired > 0 else Side.SHORT
                    ctx.market_order(self.EXEC_MARKET, side, size); self._pos = desired
        return Signal.HOLD
'''
# day map Mon0..Sun6 ; Wed=2 Thu=3 Sat=5 Sun=6
VARIANTS = {
 "V1": ([2], [],  "Wed", ""),
 "V2": ([2,5], [], "Wed,Sat", ""),
 "V3": ([2], [3],  "Wed", "Thu"),
 "V4": ([2,5], [3],"Wed,Sat", "Thu"),
 "V5": ([2,5,6], [],"Wed,Sat,Sun",""),
 "V6": ([2], [3,6],"Wed","Thu,Sun"),
}
import sys, pathlib
def write(v):
    lng, sht, ld, sd = VARIANTS[v]
    longstr = "{" + ",".join(str(x) for x in lng) + "}" if lng else "set()"
    shortstr = "{" + ",".join(str(x) for x in sht) + "}" if sht else "set()"
    code = TEMPLATE.replace("LONGSET", longstr).replace("SHORTSET", shortstr).replace("{LD}", ld).replace("{SD}", sd or "-")
    p = pathlib.Path(f"firm/research/_scratch/_wifcal/strat_{v}.py")
    p.write_text(code); return p
if __name__=="__main__":
    for v in VARIANTS: print(write(v))
