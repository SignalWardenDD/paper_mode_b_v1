import numpy as np
from .indicators import atr, donchian, nr7, rsi, ema
from .risk_cap import cap_sl_by_risk


def is_overextended_short(df):
    """
    Проверка экстремальной перепроданности для защиты от позднего шорта.
    Возвращает True, если рынок уже слишком выжат вниз.
    """
    try:
        ema20 = ema(df["close"], 20)
        a = atr(df, 14)
        r = rsi(df["close"], 2)
        
        close = df["close"].iloc[-1]
        ema20_val = ema20.iloc[-1]
        atr_val = a.iloc[-1]
        rsi_val = r.iloc[-1]
        
        # Расстояние от цены до EMA20 в единицах ATR
        dist_atr = (close - ema20_val) / atr_val if atr_val > 0 else 0
        
        # Экстремально перепроданно: цена < EMA20 на >2.5 ATR и RSI(2) < 5
        if dist_atr < -2.5 and rsi_val < 5:
            return True
    except Exception:
        pass
    return False


class BreakoutSignal:
    def __init__(self, pm):
        self.pm = pm

    def compute(self, ex, sym: str, tf: str):
        df = ex.klines(sym, tf, limit=300)
        dc_hi, dc_lo = donchian(df, self.pm["signals"]["breakout"]["donchian_len"])
        a = atr(df, 14)
        buff = self.pm["signals"]["breakout"]["buffer_atr_A"] if sym in self.pm["symbols"]["group_A"] else self.pm["signals"]["breakout"]["buffer_atr_B"]
        hi = dc_hi.iloc[-2] + buff * a.iloc[-2]
        lo = dc_lo.iloc[-2] - buff * a.iloc[-2]
        is_nr7 = bool(nr7(df).iloc[-2]) if self.pm["signals"]["breakout"]["nr7"] else False

        side = None
        if df["high"].iloc[-1] > hi:
            side = "LONG"
        elif df["low"].iloc[-1] < lo:
            # Защита от позднего шорта: не шортим, если экстремально перепроданно
            if not is_overextended_short(df):
                side = "SHORT"
            # Если перепроданно, не возвращаем SHORT сигнал

        score = 0.0
        if side:
            score = 0.55 + (0.10 if is_nr7 else 0.0)
        sl_mult = self.pm["signals"]["breakout"]["sl_atr_A"] if sym in self.pm["symbols"]["group_A"] else self.pm["signals"]["breakout"]["sl_atr_B"]
        sl_price = None
        
        # Вычисляем локальные экстремумы для возможной инверсии
        lookback = min(10, len(df) - 1)
        swing_low = df["low"].iloc[-lookback:].min() if lookback > 0 else df["low"].iloc[-1]
        swing_high = df["high"].iloc[-lookback:].max() if lookback > 0 else df["high"].iloc[-1]
        
        # Стопы для инверсии с небольшим буфером
        atr_val = a.iloc[-1]
        reversal_long_sl = swing_low - 0.3 * atr_val  # для инверсии SHORT -> LONG
        reversal_short_sl = swing_high + 0.3 * atr_val  # для инверсии LONG -> SHORT
        
        entry_price = df["close"].iloc[-1]
        
        if side == "LONG":
            sl_price = entry_price - sl_mult * a.iloc[-1]
        elif side == "SHORT":
            sl_price = entry_price + sl_mult * a.iloc[-1]
        
        # Применяем cap на риск, если задан в конфиге
        if side and sl_price is not None:
            max_risk_frac = self.pm.get("risk", {}).get("max_risk_frac", None)
            if max_risk_frac is not None:
                sl_price = cap_sl_by_risk(sl_price, entry_price, side, max_risk_frac)
        
        if side:
            base = {
                "name": "breakout",
                "side": side,
                "score": score,
                "sl_price": sl_price,
                "reversal_long_sl": reversal_long_sl,
                "reversal_short_sl": reversal_short_sl
            }
            # ЗЕРКАЛО: слабый контр-кандидат той же структуры для симметрии оценки
            mirror = base.copy()
            mirror["side"] = "SHORT" if side == "LONG" else "LONG"
            mirror["score"] = max(0.0, score - 0.04)  # минимальный штраф зеркалу (было 0.12)
            mirror["name"] = "breakout_mirror"
            # Для зеркала используем противоположные стопы
            mirror["sl_price"] = reversal_short_sl if side == "LONG" else reversal_long_sl
            
            # Быстрый импульс (3 бара) для более точного выбора направления
            try:
                if len(df) >= 4:
                    imp3 = (df["close"].iloc[-1] / df["close"].iloc[-4]) - 1.0
                    if base["side"] == "LONG":
                        base["score"] += 0.05 if imp3 > 0 else 0.0
                        mirror["score"] += 0.05 if imp3 < 0 else 0.0
                    else:  # SHORT
                        base["score"] += 0.05 if imp3 < 0 else 0.0
                        mirror["score"] += 0.05 if imp3 > 0 else 0.0
                    # не даём уйти ниже нуля
                    base["score"] = max(0.0, base["score"])
                    mirror["score"] = max(0.0, mirror["score"])
            except Exception:
                pass
            
            return [base, mirror]
        return None
