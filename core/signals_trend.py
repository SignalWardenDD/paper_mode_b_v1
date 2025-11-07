from .indicators import sma, atr, psar, donchian, kama, hma
from .risk_cap import cap_sl_by_risk


class TrendSignal:
    def __init__(self, pm):
        self.pm = pm

    def compute(self, ex, sym: str, tf: str, trend_flag: str):
        df15 = ex.klines(sym, tf, limit=400)
        df1h = ex.klines(sym, "1h", limit=300)
        
        # Используем KAMA вместо SMA для меньшего лага
        base = kama(df1h["close"], er_len=10, fast=2, slow=30)
        atr1h = atr(df1h, self.pm["signals"]["trend"]["atr1h_len"]).iloc[-1]
        c = self.pm["signals"]["trend"]["c_A"] if sym in self.pm["symbols"]["group_A"] else self.pm["signals"]["trend"]["c_B"]
        upper = base.iloc[-1] + c * atr1h
        lower = base.iloc[-1] - c * atr1h
        
        # Быстрый HMA-check с 15m для подтверждения направления (28 вместо 20 для меньшего шума)
        fast = hma(df15["close"], 28)
        close1h = df1h["close"].iloc[-1]
        trend_up = (close1h > base.iloc[-1]) and (fast.iloc[-1] > fast.iloc[-2] if len(fast) >= 2 else False)
        trend_dn = (close1h < base.iloc[-1]) and (fast.iloc[-1] < fast.iloc[-2] if len(fast) >= 2 else False)

        # PSAR flip
        sar = psar(df15)
        flip_long = df15["close"].iloc[-2] < sar.iloc[-2] and df15["close"].iloc[-1] > sar.iloc[-1]
        flip_short = df15["close"].iloc[-2] > sar.iloc[-2] and df15["close"].iloc[-1] < sar.iloc[-1]

        side = None
        # Используем быструю проверку тренда
        if trend_up and (df15["close"].iloc[-1] > upper or flip_long):
            side = "LONG"
        elif trend_dn and (df15["close"].iloc[-1] < lower or flip_short):
            side = "SHORT"
        # Fallback на старую логику если быстрая проверка не сработала
        elif trend_flag == "Up" and df15["close"].iloc[-1] > upper:
            side = "LONG"
        elif trend_flag == "Down" and df15["close"].iloc[-1] < lower:
            side = "SHORT"
        elif trend_flag == "Up" and flip_long:
            side = "LONG"
        elif trend_flag == "Down" and flip_short:
            side = "SHORT"

        # distance to donchian wall
        hi, lo = donchian(df15, 10)
        atr15 = atr(df15, 14).iloc[-1]
        min_dist = self.pm["signals"]["trend"]["min_donchian_dist_atr"] * atr15
        near_wall = False
        if side == "LONG":
            near_wall = (hi.iloc[-1] - df15["close"].iloc[-1]) < min_dist
        elif side == "SHORT":
            near_wall = (df15["close"].iloc[-1] - lo.iloc[-1]) < min_dist
        if near_wall:
            side = None

        score = 0.0
        if side:
            score = 0.50 + (0.15 if (flip_long or flip_short) else 0.0) + (0.10 if not near_wall else 0.0)
        sl_mult = self.pm["signals"]["trend"]["sl_atr_A"] if sym in self.pm["symbols"]["group_A"] else self.pm["signals"]["trend"]["sl_atr_B"]
        sl_price = None
        
        # Вычисляем локальные экстремумы для возможной инверсии
        lookback = min(10, len(df15) - 1)
        swing_low = df15["low"].iloc[-lookback:].min() if lookback > 0 else df15["low"].iloc[-1]
        swing_high = df15["high"].iloc[-lookback:].max() if lookback > 0 else df15["high"].iloc[-1]
        
        # Стопы для инверсии с небольшим буфером
        reversal_long_sl = swing_low - 0.3 * atr15
        reversal_short_sl = swing_high + 0.3 * atr15
        
        entry_price = df15["close"].iloc[-1]
        
        if side == "LONG":
            sl_price = entry_price - sl_mult * atr15
        elif side == "SHORT":
            sl_price = entry_price + sl_mult * atr15
        
        # Применяем cap на риск, если задан в конфиге
        if side and sl_price is not None:
            max_risk_frac = self.pm.get("risk", {}).get("max_risk_frac", None)
            if max_risk_frac is not None:
                sl_price = cap_sl_by_risk(sl_price, entry_price, side, max_risk_frac)
        
        if side:
            base = {
                "name": "trend",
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
            mirror["name"] = "trend_mirror"
            # Для зеркала используем противоположные стопы
            mirror["sl_price"] = reversal_short_sl if side == "LONG" else reversal_long_sl
            
            # Быстрый импульс (3 бара) для более точного выбора направления
            try:
                if len(df15) >= 4:
                    imp3 = (df15["close"].iloc[-1] / df15["close"].iloc[-4]) - 1.0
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
