import pandas as pd
from .indicators import ema, natr, adx


class DirectionRegime:
    def __init__(self, exchange, pm_cfg):
        self.ex = exchange
        self.pm = pm_cfg
        self._cache_1h = {}
        self._trend = {}
        self._natr = {}
        self._btc_bias = 0

    def refresh(self):
        # В Variant B (paper) btc-bias полностью выключен
        self._btc_bias = 0.0

        # symbols 1h
        symbols = self.pm["symbols"]["group_A"] + self.pm["symbols"]["group_B"]
        for sym in symbols:
            h1 = self.ex.klines(sym, "1h", limit=300)
            self._cache_1h[sym] = h1
            self._natr[sym] = natr(h1, self.pm["direction"]["natr_len"]).iloc[-1]
            # trend flag via EMA200 + ADX
            ema200 = ema(h1["close"], 200).iloc[-1]
            adxv = adx(h1, self.pm["direction"]["adx_len"]).iloc[-1]
            if h1["close"].iloc[-1] > ema200 and adxv >= self.pm["direction"]["adx_trend_min"]:
                self._trend[sym] = "Up"
            elif h1["close"].iloc[-1] < ema200 and adxv >= self.pm["direction"]["adx_trend_min"]:
                self._trend[sym] = "Down"
            else:
                self._trend[sym] = "None"

    def btc_bias(self) -> float:
        """Возвращает bias BTC в диапазоне [-0.3; +0.3] либо 0 при отключении."""
        if not self.pm["direction"].get("use_btc_bias", True):
            return 0.0
        return self._btc_bias

    def trend_flag(self, sym: str) -> str:
        return self._trend.get(sym, "None")

    def natr_pct(self, sym: str) -> float:
        return float(self._natr.get(sym, 0.0))

    def is_calm(self, sym: str) -> bool:
        return self.natr_pct(sym) < self.pm["direction"]["natr_skip_lt_pct"]

    def group_of(self, sym: str) -> str:
        A = self.pm["symbols"]["group_A"]
        return "A" if sym in A else "B"
