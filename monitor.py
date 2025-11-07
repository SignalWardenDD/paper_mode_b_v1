#!/usr/bin/env python3
"""
Скрипт для мониторинга Paper Mode Variant B
"""

import requests
import json
import time
from datetime import datetime

def get_positions(port=7756):
    """Получить список позиций"""
    try:
        response = requests.get(f"http://127.0.0.1:{port}/api/positions", timeout=5)
        if response.status_code == 200:
            return response.json()
        else:
            print(f"❌ Ошибка API: {response.status_code}")
            return []
    except Exception as e:
        print(f"❌ Ошибка подключения: {e}")
        return []

def format_position(pos):
    """Форматировать позицию для вывода"""
    side_emoji = "📈" if pos["side"] == "LONG" else "📉"
    tp1_status = "✅" if pos["tp1_hit"] else "⏳"
    tp2_status = "✅" if pos["tp2_hit"] else "⏳"
    
    opened_time = datetime.fromisoformat(pos["opened_at"].replace('Z', '+00:00'))
    time_ago = datetime.now().replace(tzinfo=opened_time.tzinfo) - opened_time
    
    return f"{side_emoji} {pos['symbol']} {pos['side']} @ {pos['entry']:.6f} | SL {pos['sl']:.6f} | TP1 {tp1_status} TP2 {tp2_status} | {time_ago.seconds//60}м назад"

def main():
    """Главная функция мониторинга"""
    print("🔍 Мониторинг Paper Mode Variant B")
    print("=" * 60)
    
    # Попробуем найти работающий порт
    ports = [7755, 7756, 7757, 7758, 7759]
    working_port = None
    
    for port in ports:
        try:
            response = requests.get(f"http://127.0.0.1:{port}/api/positions", timeout=2)
            if response.status_code == 200:
                working_port = port
                break
        except:
            continue
    
    if working_port is None:
        print("❌ Не удалось найти работающий дашборд")
        print("Проверьте, что система запущена: python run_paper.py")
        return
    
    print(f"🌐 Подключен к дашборду на порту {working_port}")
    print("Нажмите Ctrl+C для выхода\n")
    
    try:
        while True:
            positions = get_positions(working_port)
            
            if not positions:
                print(f"📊 {datetime.now().strftime('%H:%M:%S')} - Нет открытых позиций")
            else:
                print(f"📊 {datetime.now().strftime('%H:%M:%S')} - {len(positions)} позиций:")
                for pos in positions:
                    print(f"  {format_position(pos)}")
            
            time.sleep(10)  # Обновление каждые 10 секунд
            
    except KeyboardInterrupt:
        print("\n👋 Мониторинг остановлен")

if __name__ == "__main__":
    main()
