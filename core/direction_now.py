"""
Финальное решение о направлении сделки на основе liquidity sweep и bar control.
Входим только если есть чёткий паттерн силы стороны.
"""


def decide_trade_direction(df_15m, raw_signal):
    """
    Решает итоговое направление сделки прямо сейчас на основе:
    1. Снятие ликвидности (liquidity sweep)
    2. Контроль бара (bar control)
    
    Args:
        df_15m: DataFrame с 15m барами (должен содержать 'open', 'close', 'high', 'low')
        raw_signal: dict с полями {"side", "sl_price", "reversal_long_sl", "reversal_short_sl", "score", "name", ...}
    
    Returns:
        dict с обновлённым направлением и параметрами или None если паттерна нет
    """
    from .liquidity_sweep import detect_liquidity_sweep
    from .bar_control import bar_control
    
    if not raw_signal:
        return None
    
    try:
        sweep_result = detect_liquidity_sweep(df_15m)
        bar_result = bar_control(df_15m)
        
        # Candidate LONG: сняли ликвидность снизу + бычий контроль бара
        long_ok = (
            sweep_result is not None and
            sweep_result.sweep == "DOWN_GRAB" and
            bar_result.control == "BULL"
        )
        
        # Candidate SHORT: сняли ликвидность сверху + медвежий контроль бара
        short_ok = (
            sweep_result is not None and
            sweep_result.sweep == "UP_GRAB" and
            bar_result.control == "BEAR"
        )
        
        if long_ok and not short_ok:
            # Форсируем LONG немедленно
            entry = float(df_15m["close"].iloc[-1])
            swing_low = raw_signal.get("reversal_long_sl")
            if swing_low is None:
                swing_low = float(df_15m["low"].iloc[-1])
            
            result = raw_signal.copy()
            result["side"] = "LONG"
            result["sl_price"] = swing_low
            result["entry_hint"] = entry
            result["score"] = raw_signal.get("score", 0.0) + 0.1  # усиливаем EV
            result["name"] = raw_signal.get("name", "unknown") + "_LQ_LONG"
            result["liquidity_reason"] = "DOWN_GRAB+BULL"
            return result
        
        if short_ok and not long_ok:
            # Форсируем SHORT немедленно
            entry = float(df_15m["close"].iloc[-1])
            swing_high = raw_signal.get("reversal_short_sl")
            if swing_high is None:
                swing_high = float(df_15m["high"].iloc[-1])
            
            result = raw_signal.copy()
            result["side"] = "SHORT"
            result["sl_price"] = swing_high
            result["entry_hint"] = entry
            result["score"] = raw_signal.get("score", 0.0) + 0.1  # усиливаем EV
            result["name"] = raw_signal.get("name", "unknown") + "_LQ_SHORT"
            result["liquidity_reason"] = "UP_GRAB+BEAR"
            return result
        
        # Если нет явного паттерна - возвращаем None (не торгуем этот бар)
        return None
        
    except Exception as e:
        # При ошибке возвращаем оригинальный сигнал
        return raw_signal

