"""
Оценка рыночного контекста на 1h для буста/штрафа EV.
Определяет долгосрочную структуру (бычий/медвежий/нейтральный тренд).
"""


def find_swings(highs, lows, lookback=10):
    """Находит экстремумы для определения структуры"""
    import numpy as np
    if len(highs) < 2 * lookback or len(lows) < 2 * lookback:
        return None, None, None, None
    
    last_high = float(np.max(highs[-lookback:]))
    prev_high = float(np.max(highs[-2*lookback:-lookback]))
    last_low = float(np.min(lows[-lookback:]))
    prev_low = float(np.min(lows[-2*lookback:-lookback]))
    return last_high, prev_high, last_low, prev_low


def calc_market_context(df_1h):
    """
    Вычисляет рыночный контекст на 1h таймфрейме.
    
    Args:
        df_1h: DataFrame с 1h барами, должен содержать close, high, low
               и желательно ema20, ema50 (вычисляются если нет)
    
    Returns:
        dict с полем "bias_1h": "LONG" / "SHORT" / "NEUTRAL"
    """
    if len(df_1h) < 60:
        return {"bias_1h": "NEUTRAL"}
    
    try:
        from .indicators import ema
        
        close = float(df_1h["close"].iloc[-1])
        
        # Вычисляем EMA если их нет
        ema20 = ema(df_1h["close"], 20)
        ema50 = ema(df_1h["close"], 50)
        
        ema20_val = float(ema20.iloc[-1])
        ema50_val = float(ema50.iloc[-1])
        
        # Находим свинги
        last_high, prev_high, last_low, prev_low = find_swings(
            df_1h["high"].values,
            df_1h["low"].values,
            lookback=10
        )
        
        if last_high is None:
            return {"bias_1h": "NEUTRAL"}
        
        # Бычий контекст
        bull_ctx = (
            close > ema50_val and
            ema20_val > ema50_val and
            last_low > prev_low  # higher low
        )
        
        # Медвежий контекст
        bear_ctx = (
            close < ema50_val and
            ema20_val < ema50_val and
            last_high < prev_high  # lower high
        )
        
        if bull_ctx and not bear_ctx:
            return {"bias_1h": "LONG"}
        elif bear_ctx and not bull_ctx:
            return {"bias_1h": "SHORT"}
        else:
            return {"bias_1h": "NEUTRAL"}
            
    except Exception:
        return {"bias_1h": "NEUTRAL"}

