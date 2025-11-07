"""
Модуль для ограничения риска стоп-лосса по максимальной доле от цены входа.
"""


def cap_sl_by_risk(sl_price: float, entry_price: float, side: str, max_risk_frac: float):
    """
    Ограничивает стоп-лосс максимальной долей риска от цены входа.
    
    Args:
        sl_price: исходный уровень стоп-лосса
        entry_price: цена входа
        side: "LONG" или "SHORT"
        max_risk_frac: максимальная доля риска (например, 0.016 = 1.6%)
    
    Returns:
        Ограниченный уровень стоп-лосса
    """
    if sl_price is None or entry_price <= 0:
        return sl_price
    
    if side == "LONG":
        # Для LONG: SL должен быть ниже entry
        # Риск = (entry - sl) / entry
        risk_frac = (entry_price - sl_price) / entry_price if sl_price < entry_price else 0.0
        
        if risk_frac > max_risk_frac:
            # Поджимаем SL ближе к entry
            sl_capped = entry_price * (1.0 - max_risk_frac)
            # Не ставим SL выше исходного (берем минимум из двух)
            return max(sl_capped, sl_price)
        else:
            return sl_price
    
    else:  # SHORT
        # Для SHORT: SL должен быть выше entry
        # Риск = (sl - entry) / entry
        risk_frac = (sl_price - entry_price) / entry_price if sl_price > entry_price else 0.0
        
        if risk_frac > max_risk_frac:
            # Поджимаем SL ближе к entry
            sl_capped = entry_price * (1.0 + max_risk_frac)
            # Не ставим SL ниже исходного (берем минимум из двух)
            return min(sl_capped, sl_price)
        else:
            return sl_price

