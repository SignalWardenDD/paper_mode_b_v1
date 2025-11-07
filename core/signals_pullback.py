from .indicators import rsi, atr
from .signals_breakout import is_overextended_short
from .risk_cap import cap_sl_by_risk


class PullbackSignal:
    def __init__(self, pm):
        self.pm = pm

    def compute(self, ex, sym: str, tf: str, trend_flag: str):
        df = ex.klines(sym, tf, limit=300)
        r = rsi(df["close"], self.pm["signals"]["pullback"]["rsi_len"]) 
        a = atr(df, 14)
        side = None
        ext_bonus = 0.0
        if trend_flag == "Up":
            if r.iloc[-2] < self.pm["signals"]["pullback"]["rsi_long_extreme"]:
                side = "LONG"
                ext_bonus = 0.15
        elif trend_flag == "Down":
            if r.iloc[-2] > self.pm["signals"]["pullback"]["rsi_short_extreme"]:
                # Защита от позднего шорта: не шортим, если экстремально перепроданно
                if not is_overextended_short(df):
                    side = "SHORT"
                    ext_bonus = 0.15

        score = 0.0
        if side:
            score = 0.50 + ext_bonus
        sl_mult = self.pm["signals"]["pullback"]["sl_atr_A"] if sym in self.pm["symbols"]["group_A"] else self.pm["signals"]["pullback"]["sl_atr_B"]
        sl_price = None
        
        # Вычисляем локальные экстремумы для возможной инверсии
        lookback = min(10, len(df) - 1)
        swing_low = df["low"].iloc[-lookback:].min() if lookback > 0 else df["low"].iloc[-1]
        swing_high = df["high"].iloc[-lookback:].max() if lookback > 0 else df["high"].iloc[-1]
        
        # Стопы для инверсии с небольшим буфером
        atr_val = a.iloc[-1]
        reversal_long_sl = swing_low - 0.3 * atr_val
        reversal_short_sl = swing_high + 0.3 * atr_val
        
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
                "name": "pullback",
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
            mirror["name"] = "pullback_mirror"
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
