"""
Быстрая оценка направления (low-lag) на основе нескольких коротких индикаторов.
Используется для приоритизации сигналов без блокировки.
"""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from .indicators import hma, atr, rolling_vwap


@dataclass
class FastDirectionCtx:
    bias: str   # 'UP' / 'DOWN' / 'FLAT'
    score: float  # [-1 .. +1]
    details: dict


def _roc(series: pd.Series, length: int = 3) -> pd.Series:
    """Rate of Change"""
    return (series / series.shift(length) - 1.0)


def _heikin_ashi(df: pd.DataFrame) -> pd.DataFrame:
    """Heikin-Ashi преобразование"""
    ha = pd.DataFrame(index=df.index)
    ha['close'] = (df['open'] + df['high'] + df['low'] + df['close']) / 4.0
    
    # Вычисляем open через массив, избегая chained assignment
    ha_open_values = ha['close'].values.copy()
    if len(ha_open_values) > 0:
        ha_open_values[0] = (df['open'].iloc[0] + df['close'].iloc[0]) / 2.0
        for i in range(1, len(ha_open_values)):
            ha_open_values[i] = (ha_open_values[i-1] + ha['close'].iloc[i-1]) / 2.0
    ha['open'] = pd.Series(ha_open_values, index=ha.index)
    
    ha['high'] = df[['high','open','close']].max(axis=1)
    ha['low']  = df[['low','open','close']].min(axis=1)
    ha['body'] = ha['close'] - ha['open']
    return ha


def _choch(df: pd.DataFrame, lookback: int = 24) -> int:
    """Change of Character - слом структуры"""
    if len(df) < lookback + 1:
        return 0
    highs = df['high'].rolling(lookback).max()
    lows  = df['low'].rolling(lookback).min()
    up   = int(df['close'].iloc[-1] > highs.iloc[-2]) if len(highs) >= 2 else 0
    down = int(df['close'].iloc[-1] < lows.iloc[-2]) if len(lows) >= 2 else 0
    return 1 if up and not down else (-1 if down and not up else 0)


def analyze_fast_direction(df15: pd.DataFrame) -> FastDirectionCtx:
    """
    Анализирует быстрое направление на основе нескольких low-lag индикаторов.
    """
    if df15 is None or len(df15) < 60:
        return FastDirectionCtx('FLAT', 0.0, {'reason':'too_short'})
    
    df = df15.copy()
    a = atr(df, 14)
    
    # VWAP (24h = ~96 баров 15m)
    vwap = rolling_vwap(df, length=96)
    
    # HMA slope (28 вместо 20 для меньшего шума)
    h = hma(df['close'], 28)
    h_slope = (h - h.shift(1)) / (a + 1e-9)
    
    # ROC(3)
    roc3 = _roc(df['close'], 3)
    
    # Heikin-Ashi streak
    ha = _heikin_ashi(df)
    ha_streak = float(np.sign(ha['body']).iloc[-3:].sum() / 3.0) if len(ha) >= 3 else 0.0
    
    # CHoCH
    choch = _choch(df, lookback=24)
    
    # Компоненты
    comp = {
        'hma_slope': float(np.tanh(h_slope.iloc[-1] * 3.0)) if len(h_slope) > 0 else 0.0,
        'roc3':      float(np.tanh(roc3.iloc[-1] * 5.0)) if len(roc3) > 0 and not pd.isna(roc3.iloc[-1]) else 0.0,
        'vwap_pos':  float(np.clip((df['close'].iloc[-1] - vwap.iloc[-1]) / (a.iloc[-1]*0.8 + 1e-9), -1, 1)) if len(vwap) > 0 else 0.0,
        'ha_streak': ha_streak,
        'choch':     float(choch),
    }
    
    # Взвешенная сумма
    score = (0.35*comp['hma_slope'] +
             0.25*comp['roc3'] +
             0.20*comp['vwap_pos'] +
             0.15*comp['ha_streak'] +
             0.05*comp['choch'])
    
    bias = 'UP' if score > 0.1 else ('DOWN' if score < -0.1 else 'FLAT')
    
    return FastDirectionCtx(bias=bias, score=float(np.clip(score, -1, 1)), details=comp)


def apply_fast_direction_boost(signals, fast_ctx: FastDirectionCtx):
    """
    Применяет буст/штраф к сигналам на основе fast_direction.
    Мягкий буст/штраф: не ломаем аукцион.
    """
    if not signals:
        return signals
    
    out = []
    for s in signals:
        s2 = s.copy()
        side = s2.get('side', '').upper()
        
        if fast_ctx.bias == 'UP' and side == 'LONG':
            s2['score'] += 0.05 + 0.03*max(0.0, fast_ctx.score)  # было 0.08/0.06
            s2['name'] = s2.get('name', '') + '|FD_UP'
        elif fast_ctx.bias == 'DOWN' and side == 'SHORT':
            s2['score'] += 0.05 + 0.03*max(0.0, -fast_ctx.score)
            s2['name'] = s2.get('name', '') + '|FD_DOWN'
        elif fast_ctx.bias == 'UP' and side == 'SHORT':
            s2['score'] -= 0.04 + 0.02*max(0.0, fast_ctx.score)   # было 0.06/0.04
            s2['name'] = s2.get('name', '') + '|FD_CONTRA'
        elif fast_ctx.bias == 'DOWN' and side == 'LONG':
            s2['score'] -= 0.04 + 0.02*max(0.0, -fast_ctx.score)
            s2['name'] = s2.get('name', '') + '|FD_CONTRA'
        
        s2['score'] = max(0.0, s2['score'])  # не даём уйти в минус
        out.append(s2)
    
    return out

