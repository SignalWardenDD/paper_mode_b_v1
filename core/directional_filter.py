import numpy as np
import pandas as pd


def directional_score(df, ema_fast_length=9, ema_slow_length=21):
    """
    Определяет направление краткосрочного импульса на основе угла EMA, импульса по закрытиям и силы тела свечи.
    
    Args:
        df: DataFrame с полями ['close', 'high', 'low', 'open']
        ema_fast_length: период быстрой EMA (по умолчанию 9)
        ema_slow_length: период медленной EMA (по умолчанию 21)
    
    Returns:
        score в диапазоне [-1, +1]:
          +1  -> чистый бычий импульс (ищем только LONG)
          -1  -> чистый медвежий импульс (ищем только SHORT)
           0  -> нейтрально / пила
    """
    if len(df) < max(ema_slow_length, 5):
        return 0.0
    
    try:
        # Вычисляем EMA
        from .indicators import ema
        ema_fast = ema(df["close"], ema_fast_length)
        ema_slow = ema(df["close"], ema_slow_length)
        
        # 1. Угол EMA (наклон за последние 4 бара)
        if len(ema_fast) < 4 or len(ema_slow) < 4:
            return 0.0
        
        slope_fast = ema_fast.iloc[-1] - ema_fast.iloc[-4]
        slope_slow = ema_slow.iloc[-1] - ema_slow.iloc[-4]
        
        # Нормализуем по медленной EMA
        ema_slow_val = abs(ema_slow.iloc[-1])
        if ema_slow_val < 1e-8:
            return 0.0
        
        slope_ratio = (slope_fast - slope_slow) / ema_slow_val
        
        # 2. Импульс по закрытиям (за последние 5 баров)
        closes = df["close"].iloc[-5:].values if len(df) >= 5 else df["close"].values
        close_start = closes[0]
        close_end = closes[-1]
        
        if abs(close_start) < 1e-8:
            mom = 0.0
        else:
            mom = (close_end - close_start) / abs(close_start)
        
        # 3. Амплитуда тела последней свечи
        if len(df) < 1:
            body_strength = 0.0
        else:
            body = df["close"].iloc[-1] - df["open"].iloc[-1]
            range_ = df["high"].iloc[-1] - df["low"].iloc[-1]
            if range_ < 1e-8:
                body_strength = 0.0
            else:
                body_strength = body / range_
        
        # Комбинируем компоненты
        # Веса: 60% угол EMA, 30% импульс, 10% сила тела
        # slope_ratio уже нормализован, mom в процентах, body_strength в [-1, 1]
        raw_score = 0.6 * slope_ratio + 0.3 * mom + 0.1 * body_strength
        
        # Нормализация в диапазон [-1, +1]
        # raw_score уже должен быть в разумных пределах, но страхуемся
        normalized = max(-1.0, min(1.0, raw_score * 2))
        
        return normalized
        
    except Exception:
        return 0.0


def calc_directional_context(df, ema_fast_length=9, ema_slow_length=21):
    """
    Вычисляет направленный контекст для коррекции направления сделок.
    
    Args:
        df: DataFrame с 15m барами
        ema_fast_length: период быстрой EMA
        ema_slow_length: период медленной EMA
    
    Returns:
        dict с полями:
          - "dir_score": float в диапазоне [-1, +1]
          - "bias": "UP" / "DOWN" / "FLAT"
    """
    dir_score = directional_score(df, ema_fast_length, ema_slow_length)
    
    if dir_score > 0.25:
        bias = "UP"
    elif dir_score < -0.25:
        bias = "DOWN"
    else:
        bias = "FLAT"
    
    return {
        "dir_score": dir_score,
        "bias": bias
    }


def filter_signals_by_direction(signals, df, ev_threshold_A, ev_threshold_B, group, ema_fast_length=9, ema_slow_length=21):
    """
    Фильтрует и перенормирует EV сигналов на основе краткосрочного импульса.
    
    Args:
        signals: список сигналов [{name, side, score, sl_price, ...}, ...]
        df: DataFrame с 15m барами
        ev_threshold_A: порог EV для группы A
        ev_threshold_B: порог EV для группы B
        group: "A" или "B"
        ema_fast_length: период быстрой EMA
        ema_slow_length: период медленной EMA
    
    Returns:
        (filtered_signals, dir_score): отфильтрованные сигналы и направленный score
    """
    if not signals:
        return [], 0.0
    
    dir_score = directional_score(df, ema_fast_length, ema_slow_length)
    ev_threshold = ev_threshold_A if group == "A" else ev_threshold_B
    
    filtered = []
    for sig in signals:
        if not sig or not sig.get("side"):
            continue
        
        # Копируем сигнал, чтобы не менять оригинал
        new_sig = sig.copy()
        ev = new_sig.get("score", 0.0)
        
        if new_sig["side"] == "LONG":
            # Бонус если направление совпадает, штраф если против (симметрично и мягче)
            ev += 0.08 * max(0.0, dir_score)   # бонус по тренду
            ev -= 0.04 * max(0.0, -dir_score)  # штраф против тренда (меньше)
        else:  # SHORT
            ev += 0.08 * max(0.0, -dir_score)  # бонус если медвежий импульс
            ev -= 0.04 * max(0.0, dir_score)    # штраф если бычий импульс (меньше)
        
        new_sig["score"] = ev
        
        # Оставляем только сигналы выше порога
        if ev >= ev_threshold:
            filtered.append(new_sig)
    
    return filtered, dir_score

