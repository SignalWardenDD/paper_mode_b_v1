"""
Модуль для расчёта адаптивных TP на основе свинг-уровней и волатильности.
"""
from .indicators import atr, swing_high, swing_low


def compute_r_distance(entry: float, sl: float) -> float:
    """
    Вычисляет расстояние R между entry и SL.
    """
    if entry <= 0 or sl is None:
        return 0.0
    return abs(entry - sl)


def tp_price_from_r(entry: float, sl: float, tp_r: float, side: str) -> float:
    """
    Вычисляет цену TP на основе R-мультипликатора.
    
    Args:
        entry: цена входа
        sl: цена стоп-лосса
        tp_r: мультипликатор R для TP
        side: "LONG" или "SHORT"
    
    Returns:
        Цена TP
    """
    R = compute_r_distance(entry, sl)
    if R <= 0:
        return entry
    
    if side.upper() == "LONG":
        return entry + tp_r * R
    else:  # SHORT
        return entry - tp_r * R


def compute_adaptive_tp_r(entry: float, sl: float, side: str, df15, tp_cfg) -> tuple[float, float]:
    """
    Возвращает (tp1_r, tp2_r) с учётом близости свингов и текущей ATR(15).
    
    Args:
        entry: цена входа
        sl: цена стоп-лосса
        side: "LONG" или "SHORT"
        df15: DataFrame с 15m данными (нужен для swing и ATR)
        tp_cfg: конфигурация TP из config (risk.tp)
    
    Returns:
        (tp1_r, tp2_r) - адаптивные мультипликаторы R для TP1 и TP2
    """
    base_tp1 = float(tp_cfg.get("base_tp1_r", 1.8))
    base_tp2 = float(tp_cfg.get("base_tp2_r", 3.0))
    adapt = tp_cfg.get("adapt", {}) or {}
    
    # Если адаптация отключена или данных недостаточно - возвращаем базовые значения
    if not adapt.get("enabled", True) or df15 is None or len(df15) < 50:
        max_cap_fallback = float(adapt.get("max_tp_r_cap", 3.2)) if adapt else 3.2
        return base_tp1, min(base_tp2, max_cap_fallback)
    
    lookback = int(adapt.get("swing_lookback", 36))
    buf_atr = float(adapt.get("buffer_atr", 0.25))
    min_tp1_r = float(adapt.get("min_tp1_r", 1.20))
    min_gap_r = float(adapt.get("min_gap_r", 0.40))
    max_cap = float(adapt.get("max_tp_r_cap", 3.20))
    
    R = compute_r_distance(entry, sl)
    if R <= 0:
        return base_tp1, base_tp2
    
    atr15 = float(atr(df15, 14).iloc[-1])
    
    # Ближайший свинг и доступная дистанция до него (минус буфер в ATR)
    if side.upper() == "LONG":
        sw = swing_high(df15, lookback=lookback)
        room = max(0.0, (sw - entry) - buf_atr * atr15)
    else:  # SHORT
        sw = swing_low(df15, lookback=lookback)
        room = max(0.0, (entry - sw) - buf_atr * atr15)
    
    # Сколько R реально «вмещается» до ближайшего свинга
    room_r = room / R if R > 0 else 0.0
    
    # Верхняя планка по реализуемости (ограничиваем базовые TP этим «потолком»)
    max_real_r = max(min(room_r, max_cap), min_tp1_r)  # хотя бы min_tp1_r
    
    # Распределяем: TP2 ближе к потолку, TP1 - как 60% от доступного потолка
    tp2_r = max(min(base_tp2, max_real_r), min_tp1_r)
    
    # TP1 берём как 60% от доступного потолка, но не ниже min_tp1_r и не выше TP2
    tp1_target = max(min(base_tp1, 0.60 * max_real_r), min_tp1_r)
    tp1_r = min(tp1_target, tp2_r - min_gap_r) if tp2_r - min_gap_r > min_tp1_r else min_tp1_r
    
    # Страховка: если TP2 почти не дальше TP1 - раздвигаем в разумных пределах
    if tp2_r - tp1_r < min_gap_r:
        tp2_r = min(tp1_r + min_gap_r, max_cap)
    
    return float(tp1_r), float(tp2_r)

