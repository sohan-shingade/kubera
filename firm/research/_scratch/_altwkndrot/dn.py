from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class AltWeekendRotation(Strategy):
    PRIMARY_HEDGE = "BTC-PERP"
    ALTS = ["ARB-PERP","BNB-PERP","DOGE-PERP","LINK-PERP","XRP-PERP"]
    def __init__(self, entry_weekday=6, hold_hours=24, gross_frac=0.60):
        self.entry_weekday=entry_weekday; self.hold_hours=hold_hours; self.gross_frac=gross_frac
        self._last_hour=None; self._hold_until=-1; self._open=False
    @property
    def name(self): return f"AltWeekendRotation(wd{self.entry_weekday},H{self.hold_hours}h,gf{self.gross_frac:.2f})"
    def reset(self): self._last_hour=None; self._hold_until=-1; self._open=False
    @staticmethod
    def _wd(ts): return (ts//86400+3)%7
    @staticmethod
    def _hr(ts): return (ts//3600)%24
    def _px(self,ctx,m):
        rows=[c for c in ctx.get_candles(m,lookback=4) if getattr(c,"venue","pyth")=="pyth"]
        return rows[-1].close if rows and rows[-1].close>0 else None
    def _close_all(self,ctx):
        for m in [self.PRIMARY_HEDGE]+self.ALTS:
            for p in list(ctx.positions):
                if p.market==m: ctx.close_position(m); break
        self._open=False
    def on_candle(self,candle,history,ctx=None):
        if ctx is None: return Signal.HOLD
        hour=candle.ts//3600
        if self._last_hour is not None and hour==self._last_hour: return Signal.HOLD
        self._last_hour=hour
        if self._open and hour<=self._hold_until: return Signal.HOLD
        if self._open and hour>self._hold_until: self._close_all(ctx)
        if self._hr(candle.ts)!=0 or self._wd(candle.ts)!=self.entry_weekday: return Signal.HOLD
        eq=ctx.account.equity
        if eq<=0: return Signal.HOLD
        btc=self._px(ctx,self.PRIMARY_HEDGE)
        if btc is None: return Signal.HOLD
        ap={m:self._px(ctx,m) for m in self.ALTS if self._px(ctx,m) is not None}
        if len(ap)<3: return Signal.HOLD
        per=(self.gross_frac*eq)/len(ap)
        ctx.market_order(self.PRIMARY_HEDGE,Side.LONG,(self.gross_frac*eq)/btc)
        for m,p in ap.items(): ctx.market_order(m,Side.SHORT,per/p)
        self._open=True; self._hold_until=hour+self.hold_hours-1
        return Signal.HOLD
