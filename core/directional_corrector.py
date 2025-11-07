"""
Модуль коррекции направления сделки на основе локальной микро-динамики.
Если сигнал предлагает шорт, но рынок уже откупается (микро-импульс UP),
мы переворачиваем сигнал в LONG вместо отмены сделки.
"""


def correct_direction(signal, dir_ctx):
    """
    Корректирует направление сигнала на основе локального микро-импульса.
    
    Args:
        signal: dict с полями {"side", "sl_price", "name", "score", "entry_hint", ...}
        dir_ctx: dict с полями {"bias": "UP"/"DOWN"/"FLAT", "dir_score": float}
    
    Returns:
        (corrected_signal, was_flipped): исправленный сигнал и флаг инверсии
    """
    if not signal or not signal.get("side"):
        return signal, False
    
    side = signal["side"].upper()
    bias = dir_ctx.get("bias", "FLAT")
    
    # Если сигнал SHORT, но импульс уже UP -> инвертируем в LONG
    if side == "SHORT" and bias == "UP":
        reversal_sl = signal.get("reversal_long_sl")
        if reversal_sl is None:
            # Если нет reversal_long_sl, не можем безопасно инвертировать
            return signal, False
        
        corrected = signal.copy()
        corrected["side"] = "LONG"
        corrected["sl_price"] = reversal_sl
        corrected["original_side"] = "SHORT"
        corrected["original_name"] = signal.get("name", "unknown")
        corrected["name"] = signal.get("name", "unknown") + "_FLIPPED_LONG"
        # Сохраняем причину инверсии
        corrected["flip_reason"] = f"micro_bias_UP"
        return corrected, True
    
    # Если сигнал LONG, но импульс уже DOWN -> инвертируем в SHORT
    if side == "LONG" and bias == "DOWN":
        reversal_sl = signal.get("reversal_short_sl")
        if reversal_sl is None:
            # Если нет reversal_short_sl, не можем безопасно инвертировать
            return signal, False
        
        corrected = signal.copy()
        corrected["side"] = "SHORT"
        corrected["sl_price"] = reversal_sl
        corrected["original_side"] = "LONG"
        corrected["original_name"] = signal.get("name", "unknown")
        corrected["name"] = signal.get("name", "unknown") + "_FLIPPED_SHORT"
        corrected["flip_reason"] = f"micro_bias_DOWN"
        return corrected, True
    
    # Если направление совпадает или FLAT -> не трогаем
    return signal, False

