"""
Определение контроля бара (кто реально победил на текущей свече).
Оценивает силу бычьего или медвежьего контроля без ожидания следующей свечи.
"""


class BarControlResult:
    """Результат анализа контроля бара"""
    def __init__(self, control, strength):
        self.control = control  # "BULL" / "BEAR" / "NONE"
        self.strength = strength  # сила контроля [0..1+]


def bar_control(df):
    """
    Оценивает, кто прямо сейчас контролирует бар.
    
    Args:
        df: DataFrame с полями ['open', 'close', 'high', 'low'] и ATR14
    
    Returns:
        BarControlResult с control ("BULL" / "BEAR" / "NONE") и strength
    """
    if len(df) < 1:
        return BarControlResult("NONE", 0.0)
    
    try:
        from .indicators import atr
        
        o = float(df["open"].iloc[-1])
        c = float(df["close"].iloc[-1])
        h = float(df["high"].iloc[-1])
        l = float(df["low"].iloc[-1])
        
        # Вычисляем ATR если его нет в df
        a = atr(df, 14)
        atr_val = float(a.iloc[-1]) if len(a) > 0 else abs(h - l)
        
        body = c - o
        rng = h - l
        if rng <= 0:
            return BarControlResult("NONE", 0.0)
        
        body_frac = abs(body) / (rng + 1e-8)      # насколько бар "тельный", а не фитиль
        body_atr = abs(body) / (atr_val + 1e-8)  # насколько бар > среднего шума
        
        # где закрылся бар относительно диапазона?
        pos_in_range = (c - l) / (rng + 1e-8)     # 1 = верх диапазона, 0 = низ диапазона
        
        # бычий контроль
        bull_score = 0.0
        if body > 0:
            # крупное тело, закрытие ближе к хай
            bull_score = 0.5 * body_frac + 0.3 * body_atr + 0.2 * pos_in_range
        
        # медвежий контроль
        bear_score = 0.0
        if body < 0:
            # крупное медвежье тело, закрытие ближе к лоу
            bear_score = 0.5 * body_frac + 0.3 * body_atr + 0.2 * (1.0 - pos_in_range)
        
        if bull_score > bear_score and bull_score > 0.5:
            return BarControlResult("BULL", bull_score)
        if bear_score > bull_score and bear_score > 0.5:
            return BarControlResult("BEAR", bear_score)
        
        return BarControlResult("NONE", 0.0)
        
    except Exception:
        return BarControlResult("NONE", 0.0)

