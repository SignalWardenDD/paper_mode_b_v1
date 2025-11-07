import numpy as np
import pandas as pd


def sma(series: pd.Series, length: int) -> pd.Series:
    return series.rolling(length).mean()


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def atr(df: pd.DataFrame, length: int) -> pd.Series:
    h, l, c = df["high"], df["low"], df["close"].shift(1)
    tr = pd.concat([(h - l).abs(), (h - c).abs(), (l - c).abs()], axis=1).max(axis=1)
    return tr.rolling(length).mean()


def natr(df: pd.DataFrame, length: int) -> pd.Series:
    _atr = atr(df, length)
    return 100.0 * _atr / df["close"]


def rsi(series: pd.Series, length: int) -> pd.Series:
    delta = series.diff()
    up = (delta.clip(lower=0)).rolling(length).mean()
    down = (-delta.clip(upper=0)).rolling(length).mean()
    rs = up / (down + 1e-12)
    return 100.0 - (100.0 / (1.0 + rs))


def adx(df: pd.DataFrame, length: int) -> pd.Series:
    # Simplified ADX
    up_move = df["high"].diff()
    down_move = -df["low"].diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    tr = atr(df, 1)
    plus_di = 100 * pd.Series(plus_dm, index=df.index).rolling(length).sum() / (tr.rolling(length).sum() + 1e-12)
    minus_di = 100 * pd.Series(minus_dm, index=df.index).rolling(length).sum() / (tr.rolling(length).sum() + 1e-12)
    dx = (100 * (plus_di - minus_di).abs() / ((plus_di + minus_di) + 1e-12))
    return dx.rolling(length).mean()


def psar(df: pd.DataFrame, af_step=0.02, af_max=0.2) -> pd.Series:
    # Very compact PSAR implementation (returns SAR only)
    high = df["high"].values
    low = df["low"].values
    sar = np.zeros(len(df))
    bull = True
    af = af_step
    ep = low[0]
    sar[0] = low[0]
    for i in range(1, len(df)):
        prev_sar = sar[i-1]
        if bull:
            sar[i] = prev_sar + af * (ep - prev_sar)
            sar[i] = min(sar[i], low[i-1], low[i])
            if high[i] > ep:
                ep = high[i]
                af = min(af + af_step, af_max)
            if low[i] < sar[i]:
                bull = False
                sar[i] = ep
                ep = low[i]
                af = af_step
        else:
            sar[i] = prev_sar + af * (ep - prev_sar)
            sar[i] = max(sar[i], high[i-1], high[i])
            if low[i] < ep:
                ep = low[i]
                af = min(af + af_step, af_max)
            if high[i] > sar[i]:
                bull = True
                sar[i] = ep
                ep = high[i]
                af = af_step
    return pd.Series(sar, index=df.index)


def donchian(df: pd.DataFrame, length: int):
    high = df["high"].rolling(length).max()
    low = df["low"].rolling(length).min()
    return high, low


def nr7(df: pd.DataFrame) -> pd.Series:
    rng = df["high"] - df["low"]
    return rng == rng.rolling(7).min()


def hma(series: pd.Series, length: int = 20) -> pd.Series:
    """Hull Moving Average - менее лаговая MA"""
    wma = lambda s, n: s.rolling(n).apply(lambda x: np.dot(x, np.arange(1, n+1)) / (n*(n+1)/2), raw=True)
    half = max(1, length//2)
    sqrt = max(1, int(np.sqrt(length)))
    return wma(2*wma(series, half) - wma(series, length), sqrt)


def kama(series: pd.Series, er_len: int = 10, fast: int = 2, slow: int = 30) -> pd.Series:
    """Kaufman Adaptive Moving Average - адаптивная MA"""
    change = (series - series.shift(er_len)).abs()
    volatility = series.diff().abs().rolling(er_len).sum()
    er = change / (volatility + 1e-12)
    sc = (er*(2/(fast+1) - 2/(slow+1)) + 2/(slow+1))**2
    out = pd.Series(index=series.index, dtype=float)
    out.iloc[0] = series.iloc[0]
    for i in range(1, len(series)):
        out.iloc[i] = out.iloc[i-1] + sc.iloc[i]*(series.iloc[i] - out.iloc[i-1])
    return out


def rolling_vwap(df: pd.DataFrame, length: int = 96) -> pd.Series:
    """Rolling Volume Weighted Average Price"""
    tp = (df['high'] + df['low'] + df['close'])/3.0
    pv = tp * df['volume'].fillna(0)
    num = pv.rolling(length, min_periods=1).sum()
    den = df['volume'].fillna(0).rolling(length, min_periods=1).sum() + 1e-12
    return num/den


def swing_high(df: pd.DataFrame, lookback: int = 36) -> float:
    """Ближайший значимый свинг-хай (максимум за lookback баров, с задержкой на 1 бар)"""
    if len(df) < 2:
        return float(df['high'].iloc[-1]) if len(df) > 0 else 0.0
    return float(df['high'].rolling(lookback, min_periods=2).max().iloc[-2])


def swing_low(df: pd.DataFrame, lookback: int = 36) -> float:
    """Ближайший значимый свинг-лой (минимум за lookback баров, с задержкой на 1 бар)"""
    if len(df) < 2:
        return float(df['low'].iloc[-1]) if len(df) > 0 else 0.0
    return float(df['low'].rolling(lookback, min_periods=2).min().iloc[-2])
