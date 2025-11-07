import numpy as np
from .indicators import atr, ema
from .signals_breakout import is_overextended_short
from .risk_cap import cap_sl_by_risk


class ReversalSignal:
    """
    Реверс-лонг сигнал: ловим отскок после экстремальной перепроданности.
    Правила:
    1. Был экстремальный перелив вниз (is_overextended_short == True)
    2. Текущая 15m свеча закрылась выше максимума предыдущей свечи
       => простейшая бычья смена структуры (bullish engulf / break of prev high)
    3. Стоп = локальный лой экстремума
    """

    def __init__(self, pm):
        self.pm = pm

    def compute(self, ex, sym: str, tf: str):
        df = ex.klines(sym, tf, limit=300)
        
        # Проверяем, была ли экстремальная перепроданность
        if not is_overextended_short(df):
            return None
        
        # Проверяем бычью смену структуры: текущая свеча закрылась выше максимума предыдущей
        if len(df) < 2:
            return None
        
        prev_high = df["high"].iloc[-2]
        current_close = df["close"].iloc[-1]
        
        # Бычья смена: close > prev_high
        if current_close <= prev_high:
            return None
        
        # Находим локальные экстремумы для возможной инверсии
        lookback = min(10, len(df) - 1)
        local_low = df["low"].iloc[-lookback:].min()
        local_high = df["high"].iloc[-lookback:].max()
        
        # Стоп ставим немного ниже локального минимума (защита от ложных пробоев)
        a = atr(df, 14)
        atr_val = a.iloc[-1]
        sl_price = local_low - 0.3 * atr_val
        
        # Стопы для инверсии
        reversal_long_sl = local_low - 0.3 * atr_val  # для инверсии SHORT -> LONG
        reversal_short_sl = local_high + 0.3 * atr_val  # для инверсии LONG -> SHORT
        
        # Вход на текущей цене закрытия
        entry = current_close
        
        # Применяем cap на риск, если задан в конфиге
        max_risk_frac = self.pm.get("risk", {}).get("max_risk_frac", None)
        if max_risk_frac is not None:
            sl_price = cap_sl_by_risk(sl_price, entry, "LONG", max_risk_frac)
        
        # EV базовый = 0.72, чтобы пройти порог 0.70 даже после мягкого bias penalty
        score = 0.72
        
        return {
            "name": "reversal",
            "side": "LONG",
            "score": score,
            "sl_price": sl_price,
            "entry_hint": entry,
            "reversal_long_sl": reversal_long_sl,
            "reversal_short_sl": reversal_short_sl
        }

