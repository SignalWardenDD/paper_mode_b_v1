"""
Micro-momentum guard: проверяет импульс последних 3×15m баров
и штрафует входы против свежего импульса.
"""
import numpy as np
import pandas as pd


def micro_momo_guard(df15: pd.DataFrame, side: str):
    """
    Возвращает штраф EV за вход против суммарного импульса последних 3×15m баров.
    
    Args:
        df15: DataFrame с колонкой 'close'
        side: "LONG" или "SHORT"
    
    Returns:
        (penalty, tag) где penalty - штраф к EV, tag - тег для логирования
    """
    if df15 is None or len(df15) < 5:
        return 0.0, "|MM_NONE"
    
    try:
        closes = df15['close']
        # Логарифмическая доходность за последние 3 бара
        ret1 = np.log(closes.iloc[-1] / closes.iloc[-2])
        ret2 = np.log(closes.iloc[-2] / closes.iloc[-3])
        ret3 = np.log(closes.iloc[-3] / closes.iloc[-4])
        s = ret1 + ret2 + ret3  # суммарный импульс
        
        # Нормируем мягко через tanh
        s = float(np.tanh(s * 30.0))  # ≈ [-1..+1]
        
        pen = 0.0
        tag = "|MM_NONE"
        
        if side == "SHORT" and s > 0.10:
            # Штраф за шорт против ап-импульса
            pen = -0.08 - 0.04*max(0.0, s)
            tag = "|MM_CONTRA_UP"
        elif side == "LONG" and s < -0.10:
            # Штраф за лонг против даун-импульса
            pen = -0.08 - 0.04*max(0.0, -s)
            tag = "|MM_CONTRA_DN"
        
        return pen, tag
    except Exception:
        return 0.0, "|MM_NONE"

