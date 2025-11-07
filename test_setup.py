#!/usr/bin/env python3
"""
Тестовый скрипт для проверки готовности Paper Mode Variant B
"""

def test_imports():
    """Тестируем все импорты"""
    try:
        from core.config import load_config
        from core.exchange_binance import BinanceREST
        from core.portfolio import Portfolio
        from core.regime import DirectionRegime
        from core.signals_breakout import BreakoutSignal
        from core.signals_pullback import PullbackSignal
        from core.signals_trend import TrendSignal
        from core.auction import Auction
        from core.paper_broker import PaperBroker
        from core.exits_partials import PartialsExitManager
        from core.dashboard import run_dashboard
        from core.utils import now_utc, sleep_seconds
        print("✅ Все импорты успешны")
        return True
    except Exception as e:
        print(f"❌ Ошибка импорта: {e}")
        return False

def test_config():
    """Тестируем загрузку конфигурации"""
    try:
        from core.config import load_config
        cfg = load_config("config/paper_mode.yaml")
        pm = cfg["paper_mode"]
        
        # Проверяем основные секции
        required_sections = ["symbols", "timeframes", "costs", "sizing", "direction", 
                           "signals", "auction", "execution", "exits"]
        for section in required_sections:
            if section not in pm:
                print(f"❌ Отсутствует секция {section} в конфиге")
                return False
        
        print("✅ Конфигурация загружена корректно")
        return True
    except Exception as e:
        print(f"❌ Ошибка конфигурации: {e}")
        return False

def test_exchange():
    """Тестируем подключение к Binance"""
    try:
        from core.exchange_binance import BinanceREST
        exchange = BinanceREST()
        
        # Тестируем получение символов
        symbols = exchange.symbols_all()
        if not symbols or len(symbols) < 10:
            print("❌ Не удалось получить список символов")
            return False
            
        # Тестируем получение тикера для BTC
        ticker = exchange.ticker("BTCUSDT")
        if not ticker or not ticker.get("last"):
            print("❌ Не удалось получить тикер BTC")
            return False
            
        print("✅ Подключение к Binance работает")
        return True
    except Exception as e:
        print(f"❌ Ошибка подключения к Binance: {e}")
        return False

def test_indicators():
    """Тестируем индикаторы"""
    try:
        import pandas as pd
        import numpy as np
        from core.indicators import sma, ema, atr, rsi, adx, psar, donchian, nr7
        
        # Создаем тестовые данные
        data = {
            'open': [100, 101, 102, 103, 104],
            'high': [101, 102, 103, 104, 105],
            'low': [99, 100, 101, 102, 103],
            'close': [100.5, 101.5, 102.5, 103.5, 104.5],
            'volume': [1000, 1100, 1200, 1300, 1400]
        }
        df = pd.DataFrame(data)
        
        # Тестируем индикаторы
        sma_result = sma(df['close'], 3)
        ema_result = ema(df['close'], 3)
        atr_result = atr(df, 3)
        rsi_result = rsi(df['close'], 3)
        adx_result = adx(df, 3)
        psar_result = psar(df)
        hi, lo = donchian(df, 3)
        nr7_result = nr7(df)
        
        print("✅ Все индикаторы работают")
        return True
    except Exception as e:
        print(f"❌ Ошибка индикаторов: {e}")
        return False

def main():
    """Главная функция тестирования"""
    print("🧪 Тестирование Paper Mode Variant B...")
    print("=" * 50)
    
    tests = [
        ("Импорты", test_imports),
        ("Конфигурация", test_config),
        ("Binance API", test_exchange),
        ("Индикаторы", test_indicators)
    ]
    
    passed = 0
    total = len(tests)
    
    for test_name, test_func in tests:
        print(f"\n🔍 {test_name}...")
        if test_func():
            passed += 1
        else:
            print(f"❌ Тест {test_name} провален")
    
    print("\n" + "=" * 50)
    print(f"📊 Результат: {passed}/{total} тестов пройдено")
    
    if passed == total:
        print("🎉 Все тесты пройдены! Система готова к запуску.")
        print("\nДля запуска выполните:")
        print("  python run_paper.py")
        print("\nДашборд будет доступен на: http://127.0.0.1:7755")
    else:
        print("⚠️  Некоторые тесты провалены. Проверьте настройки.")
    
    return passed == total

if __name__ == "__main__":
    main()
