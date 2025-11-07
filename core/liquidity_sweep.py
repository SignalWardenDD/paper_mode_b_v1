"""
Детекция снятия ликвидности (liquidity sweep).
Определяет, когда цена проколола локальный экстремум и вернулась обратно.
"""


class LiquiditySweepResult:
    """Результат детекции ликвидности"""
    def __init__(self, sweep, level_taken, reclaimed):
        self.sweep = sweep  # "DOWN_GRAB" / "UP_GRAB" / None
        self.level_taken = level_taken  # уровень, который прокололи
        self.reclaimed = reclaimed  # удержали ли возврат


def detect_liquidity_sweep(df):
    """
    Детектирует снятие ликвидности на текущем баре.
    
    DOWN_GRAB (бычий сценарий):
      текущая свеча сделала low ниже предыдущего минимума,
      но закрылась выше предыдущего минимума -> ложный пробой вниз.
    
    UP_GRAB (медвежий сценарий):
      текущая свеча сделала high выше предыдущего максимума,
      но закрылась ниже предыдущего максимума -> ложный пробой вверх.
    
    Args:
        df: DataFrame с полями ['high', 'low', 'open', 'close']
    
    Returns:
        LiquiditySweepResult или None
    """
    if len(df) < 4:
        return None
    
    try:
        # Берём экстремумы предыдущих баров (2-3 бара назад, без текущего)
        prev_lows = df["low"].iloc[-4:-1]
        prev_highs = df["high"].iloc[-4:-1]
        
        ref_low = prev_lows.min()
        ref_high = prev_highs.max()
        
        # Текущая свеча
        cur_low = df["low"].iloc[-1]
        cur_high = df["high"].iloc[-1]
        cur_close = df["close"].iloc[-1]
        
        # Проверка на снятие ликов снизу (бычий сигнал)
        if cur_low < ref_low and cur_close > ref_low:
            return LiquiditySweepResult(
                sweep="DOWN_GRAB",
                level_taken=ref_low,
                reclaimed=True
            )
        
        # Проверка на снятие ликов сверху (медвежий сигнал)
        if cur_high > ref_high and cur_close < ref_high:
            return LiquiditySweepResult(
                sweep="UP_GRAB",
                level_taken=ref_high,
                reclaimed=True
            )
        
        return None
        
    except Exception:
        return None

