# -*- coding: utf-8 -*-
from __future__ import annotations
from typing import Dict, List, Optional, Literal

Side = Literal["LONG","SHORT"]

def recent_direction_pain_for_symbol(portfolio, sym: str, side: Side, max_trades: int = 10, min_losses: int = 2) -> bool:
    """
    «Боль по направлению»: в последних N трейдах по символу и стороне преобладали убытки.
    Буферная реализация, чтобы соответствовать пейпер-логике.
    """
    trades = getattr(portfolio, "trades", []) or []
    losses = 0
    count  = 0
    for t in reversed(trades):
        if t.get("symbol") != sym:
            continue
        if t.get("side") != side:
            continue
        if t.get("type") != "CLOSE":  # только закрытые сделки
            continue
        pnl = float(t.get("pnl_usdt", t.get("pnl", 0.0)))
        count += 1
        if pnl < 0:
            losses += 1
        if count >= max_trades:
            break
    return (count >= min_losses) and (losses >= min_losses)

def detect_capitulation_reversal(exchange_pub, sym: str, entry_tf: str = "15m", regime_tf: str = "1h") -> Optional[str]:
    """
    Упрощённая капт.-реверсия: широкий хвост/свиток ликвидности против тренда на 15m при слабом 1h-тренде.
    Возвращает "UP" | "DOWN" | None.
    """
    try:
        df15 = exchange_pub.klines(sym, entry_tf, limit=120)
        df1h = exchange_pub.klines(sym, regime_tf, limit=60)
    except Exception:
        return None

    if df15 is None or len(df15) < 20 or df1h is None or len(df1h) < 20:
        return None

    # Проксируем тренд через EMA200/наклон цены (минимальная буферная логика)
    c1h = float(df1h["close"].iloc[-1])
    p1h = float(df1h["close"].iloc[-21])  # ~ 21 час назад
    trend_up = c1h > p1h * 1.002  # +0.2% и больше — слабый ап-тренд
    trend_dn = c1h < p1h * 0.998  # -0.2% и меньше — слабый даун-тренд

    # На 15m: последний бар с длинным хвостом и нетто-разворотом
    o = float(df15["open"].iloc[-1]); h = float(df15["high"].iloc[-1]); l = float(df15["low"].iloc[-1]); c = float(df15["close"].iloc[-1])
    rng = max(1e-12, h - l)
    upper_wick = h - max(o, c)
    lower_wick = min(o, c) - l

    long_upper = upper_wick / rng >= 0.55
    long_lower = lower_wick / rng >= 0.55

    # Если тренд вниз, но свеча с длинным нижним хвостом и закрытием > open — возможная капт. вверх
    if trend_dn and long_lower and c > o:
        return "UP"
    # Если тренд вверх, но свеча с длинным верхним хвостом и закрытием < open — возможная капт. вниз
    if trend_up and long_upper and c < o:
        return "DOWN"
    return None

def detect_blowoff_top(exchange_pub, sym: str, entry_tf: str = "15m", regime_tf: str = "1h") -> bool:
    """
    Обратный сценарий капитуляции: blowoff top.
    Если был памп вверх > pump_pct и затем обвал >= drop_pct,
    значит произошёл 'blowoff top' (разгрузка вверх).
    """
    try:
        df15 = exchange_pub.klines(sym, entry_tf, limit=40)
        if df15 is None or len(df15) < 10:
            return False

        bars_needed = max(2, 180 // 15)  # lookback_minutes = 180
        recent = df15.iloc[-bars_needed:]

        local_low = recent["low"].min()
        local_high = recent["high"].max()
        last_close = recent["close"].iloc[-1]

        if local_low <= 0:
            return False

        pump = (local_high - local_low) / local_low  # процент роста
        retrace = (local_high - last_close) / local_high if local_high > 0 else 0.0  # процент отката

        if pump >= 0.20 and retrace >= 0.10:  # pump_pct=0.20, drop_pct=0.10
            return True
    except Exception:
        pass
    return False

def build_symbol_bias_block(exchange_pub, portfolio, dreg, symbols: List[str], entry_tf: str = "15m", regime_tf: str = "1h") -> Dict[str, str]:
    """
    Собирает блокировки направления по символам:
      NO_LONG / NO_SHORT — на основе капт.-реверсии/blowoff top и «боли» по последним сделкам.
    """
    block: Dict[str, str] = {}
    for sym in symbols:
        # Кандидат на разворот вверх (капитуляция вниз + откуп):
        capit_up = detect_capitulation_reversal(exchange_pub, sym, entry_tf, regime_tf) == "UP"
        pain_short = recent_direction_pain_for_symbol(portfolio, sym, "SHORT")
        
        if capit_up and pain_short:
            # Только если структура показывает "пролив закончился" 
            # И мы уже чувствуем боль от убыточных шортов
            block[sym] = "NO_SHORT"

        # Кандидат на разворот вниз (blowoff top + откат):
        blowoff_down = detect_blowoff_top(exchange_pub, sym, entry_tf, regime_tf)
        pain_long = recent_direction_pain_for_symbol(portfolio, sym, "LONG")
        
        if blowoff_down and pain_long:
            # Только если структура показывает "памп закончился"
            # И мы уже чувствуем боль от убыточных лонгов
            block[sym] = "NO_LONG"
    return block

def symbol_side_allowed(
    sym: str,
    side: Side,
    dreg,
    portfolio,
    symbol_bias_block: Dict[str, str],
    ev_obj: dict,
    pm: dict,
    max_same_side_per_group: int = 999
) -> bool:
    """
    Разрешение стороны, согласованное с пейпер-логикой:
    - если pm['guards_in_paper'] == False → NO BIAS ENFORCEMENT (как в пейпере);
    - запрет повторного открытия по уже открытому символу;
    - при guards_in_paper == True: уважение локального bias-блока (NO_LONG/NO_SHORT);
    - групповые лимиты не применяем (в пейпере выключены).
    """
    guards_in_paper = bool(pm.get("risk", {}).get("guards_in_paper", False))

    # уже открытая позиция по символу — не открываем
    if hasattr(portfolio, "has_open_position") and portfolio.has_open_position(sym):
        return False

    # локальные блокировки направления — только если явно включены
    if guards_in_paper:
        block = symbol_bias_block.get(sym)
        if block == "NO_LONG" and side == "LONG":
            return False
        if block == "NO_SHORT" and side == "SHORT":
            return False

    # при необходимости можно добавить мягкий групповой лимит
    return True

