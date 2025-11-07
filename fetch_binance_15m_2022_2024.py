#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Скачивает 15m OHLCV с Binance для списка пар за 2022–2024 годы.
Приоритет: USDT-M perpetual (linear swap). Если нет фьючерса — пробует спот.
Сохраняет CSV в ./data/binance_15m_2022_2024/

Зависимости:
  pip install ccxt pandas python-dateutil

Запуск:
  python fetch_binance_15m_2022_2024.py
"""

import os, time, math, sys
from datetime import datetime, timezone
from typing import Optional
from dateutil import parser as dtp
import pandas as pd
import ccxt

# --- настройки ---
SYMBOLS_IN = ["ADAUSDT", "LTCUSDT", "HBARUSDT", "WIFUSDT", "ENAUSDT", "DOGEUSDT", "PNUTUSDT"]
TIMEFRAME = "15m"
START_ISO = "2022-01-01T00:00:00Z"
END_ISO   = "2024-12-31T23:59:59Z"
OUT_DIR = os.path.join("data", "binance_15m_2022_2024")
LIMIT = 1500  # лимит Binance per request

os.makedirs(OUT_DIR, exist_ok=True)

def ts_ms(dt_iso: str) -> int:
    return int(dtp.parse(dt_iso).replace(tzinfo=timezone.utc).timestamp() * 1000)

START_MS = ts_ms(START_ISO)
END_MS   = ts_ms(END_ISO)

def init_exchange(default_type: str):
    return ccxt.binance({
        "enableRateLimit": True,
        "options": {
            "defaultType": default_type,  # "future" для USDT-M, "spot" для спота
        },
    })

def resolve_symbol_future(ex: ccxt.binance, base_quote: str) -> Optional[str]:
    """
    Для USDT-M в ccxt унифицированный символ выглядит как 'ADA/USDT:USDT' (linear swap).
    Пытаемся собрать такой символ и проверить, что он существует и это swap.
    """
    unified = None
    base = base_quote[:-4] if base_quote.endswith("USDT") else base_quote
    candidate = f"{base}/USDT:USDT"
    try:
        m = ex.market(candidate)
        if m and m.get("type") == "swap" and m.get("linear"):
            unified = m["symbol"]  # подтвержденный ccxt unified
    except Exception:
        unified = None
    return unified

def resolve_symbol_spot(ex: ccxt.binance, base_quote: str) -> Optional[str]:
    # спот — 'ADA/USDT'
    base = base_quote[:-4] if base_quote.endswith("USDT") else base_quote
    candidate = f"{base}/USDT"
    try:
        m = ex.market(candidate)
        if m and m.get("spot"):
            return m["symbol"]
    except Exception:
        pass
    return None

def fetch_ohlcv_all(ex: ccxt.binance, symbol: str, timeframe: str, start_ms: int, end_ms: int, limit: int = 1500):
    """
    Идём батчами от start_ms до end_ms включительно. Возвращает список [t, o, h, l, c, v].
    """
    out = []
    since = start_ms
    while True:
        if since > end_ms:
            break
        try:
            batch = ex.fetch_ohlcv(symbol, timeframe=timeframe, since=since, limit=limit)
        except Exception as e:
            print(f"[{symbol}] fetch error at {since}: {e}")
            time.sleep(ex.rateLimit / 1000)
            continue

        if not batch:
            # если пусто, двигаем окно чуть вперёд, чтобы не зациклиться
            since += (limit * ex.parse_timeframe(timeframe) * 1000)
            continue

        # фильтруем по границам
        for row in batch:
            t = int(row[0])
            if t < start_ms: 
                continue
            if t > end_ms:
                break
            out.append(row)

        # следующий since
        last_t = int(batch[-1][0])
        tf_ms = ex.parse_timeframe(timeframe) * 1000
        next_since = last_t + tf_ms

        # защита от зависания
        if next_since <= since:
            next_since = since + tf_ms
        since = next_since

        # уважать rate limit
        time.sleep(ex.rateLimit / 1000)

    # дубликаты/сортировка
    out = sorted({tuple(x) for x in out}, key=lambda r: r[0])
    return out

def save_csv(rows, path):
    if not rows:
        print(f"[skip] no data → {path}")
        return
    df = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close", "volume"])
    df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
    df.to_csv(path, index=False)
    print(f"[ok] saved {len(df)} rows → {path}")

def main():
    # 1) Инициализируем оба коннектора: futures и spot
    ex_fut = init_exchange("future")
    ex_spot = init_exchange("spot")

    print("[info] Loading markets...")
    ex_fut.load_markets()
    ex_spot.load_markets()
    print(f"[info] Markets loaded: futures={len(ex_fut.markets)}, spot={len(ex_spot.markets)}")

    for sym in SYMBOLS_IN:
        # сначала пробуем USDT-M perpetual
        fut_sym = resolve_symbol_future(ex_fut, sym)
        use_spot = False
        if fut_sym:
            unified = fut_sym
            venue = "futures"
        else:
            # fallback: спот
            spot_sym = resolve_symbol_spot(ex_spot, sym)
            if spot_sym:
                unified = spot_sym
                venue = "spot"
                use_spot = True
            else:
                print(f"[warn] {sym}: ни фьючерса, ни спота не найдено — пропуск")
                continue

        print(f"[start] {sym} → {unified} ({venue}), timeframe={TIMEFRAME}")
        ex = ex_spot if use_spot else ex_fut

        rows = fetch_ohlcv_all(ex, unified, TIMEFRAME, START_MS, END_MS, LIMIT)

        # сохраняем
        safe = unified.replace("/", "_").replace(":", "_")
        fname = f"{safe}_{TIMEFRAME}_2022_2024_{venue}.csv"
        save_csv(rows, os.path.join(OUT_DIR, fname))

if __name__ == "__main__":
    main()

