#!/usr/bin/env python3
"""
Демонстрационный скрипт для Paper Mode Variant B
Показывает автоматическое открытие браузера
"""

import subprocess
import time
import requests

def find_dashboard_port():
    """Найти порт работающего дашборда"""
    ports = [7755, 7756, 7757, 7758, 7759]
    for port in ports:
        try:
            response = requests.get(f"http://127.0.0.1:{port}/api/positions", timeout=2)
            if response.status_code == 200:
                return port
        except:
            continue
    return None

def open_browser(url):
    """Открыть браузер с URL"""
    print(f"🌐 Открываю браузер: {url}")
    try:
        # Для macOS
        subprocess.run(["open", url], check=True)
        print("✅ Браузер открыт успешно")
    except:
        try:
            # Для Linux
            subprocess.run(["xdg-open", url], check=True)
            print("✅ Браузер открыт успешно")
        except:
            try:
                # Для Windows
                subprocess.run(["start", url], shell=True, check=True)
                print("✅ Браузер открыт успешно")
            except:
                print("❌ Не удалось открыть браузер автоматически")
                print(f"   Откройте вручную: {url}")

def main():
    print("🎬 Демонстрация автоматического открытия браузера")
    print("=" * 50)
    
    # Ищем работающий дашборд
    port = find_dashboard_port()
    
    if port:
        url = f"http://127.0.0.1:{port}"
        print(f"✅ Найден дашборд на порту {port}")
        
        # Открываем браузер
        open_browser(url)
        
        # Показываем информацию о позициях
        try:
            response = requests.get(f"{url}/api/positions", timeout=5)
            if response.status_code == 200:
                positions = response.json()
                print(f"\n📊 Статус позиций:")
                if positions:
                    for pos in positions:
                        side_emoji = "📈" if pos["side"] == "LONG" else "📉"
                        print(f"  {side_emoji} {pos['symbol']} {pos['side']} @ {pos['entry']:.6f}")
                else:
                    print("  Нет открытых позиций")
        except Exception as e:
            print(f"⚠️  Ошибка получения данных: {e}")
    else:
        print("❌ Дашборд не найден")
        print("   Запустите систему: python run_paper.py")

if __name__ == "__main__":
    main()
