#!/usr/bin/env python3
"""
Скрипт управления Paper Mode Variant B
"""

import subprocess
import sys
import time
import requests
import signal
import os

class PaperModeController:
    def __init__(self):
        self.main_process = None
        self.monitor_process = None
        
    def start_system(self):
        """Запустить торговую систему"""
        print("🚀 Запуск Paper Mode Variant B...")
        
        if self.is_system_running():
            print("⚠️  Система уже запущена")
            return True
            
        try:
            self.main_process = subprocess.Popen(
                [sys.executable, "run_paper.py"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            
            # Ждем немного для инициализации
            time.sleep(3)
            
            if self.main_process.poll() is None:
                print("✅ Торговая система запущена")
                return True
            else:
                stdout, stderr = self.main_process.communicate()
                print(f"❌ Ошибка запуска: {stderr}")
                return False
                
        except Exception as e:
            print(f"❌ Ошибка: {e}")
            return False
    
    def start_monitor(self):
        """Запустить мониторинг"""
        print("📊 Запуск мониторинга...")
        
        try:
            self.monitor_process = subprocess.Popen(
                [sys.executable, "monitor.py"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            print("✅ Мониторинг запущен")
            return True
        except Exception as e:
            print(f"❌ Ошибка мониторинга: {e}")
            return False
    
    def stop_system(self):
        """Остановить систему"""
        print("🛑 Остановка системы...")
        
        if self.main_process and self.main_process.poll() is None:
            self.main_process.terminate()
            self.main_process.wait()
            print("✅ Торговая система остановлена")
        
        if self.monitor_process and self.monitor_process.poll() is None:
            self.monitor_process.terminate()
            self.monitor_process.wait()
            print("✅ Мониторинг остановлен")
    
    def is_system_running(self):
        """Проверить, запущена ли система"""
        try:
            # Проверяем процессы
            result = subprocess.run(
                ["pgrep", "-f", "run_paper.py"],
                capture_output=True,
                text=True
            )
            return result.returncode == 0
        except:
            return False
    
    def get_dashboard_url(self):
        """Получить URL дашборда"""
        ports = [7755, 7756, 7757, 7758, 7759]
        for port in ports:
            try:
                response = requests.get(f"http://127.0.0.1:{port}/api/positions", timeout=2)
                if response.status_code == 200:
                    return f"http://127.0.0.1:{port}"
            except:
                continue
        return None
    
    def show_status(self):
        """Показать статус системы"""
        print("📊 Статус Paper Mode Variant B")
        print("=" * 40)
        
        if self.is_system_running():
            print("✅ Торговая система: ЗАПУЩЕНА")
            
            dashboard_url = self.get_dashboard_url()
            if dashboard_url:
                print(f"🌐 Дашборд: {dashboard_url}")
                
                # Показать позиции
                try:
                    response = requests.get(f"{dashboard_url}/api/positions", timeout=5)
                    if response.status_code == 200:
                        positions = response.json()
                        print(f"📈 Открытых позиций: {len(positions)}")
                        for pos in positions:
                            side_emoji = "📈" if pos["side"] == "LONG" else "📉"
                            print(f"  {side_emoji} {pos['symbol']} {pos['side']} @ {pos['entry']:.6f}")
                    else:
                        print("⚠️  Не удалось получить данные о позициях")
                except Exception as e:
                    print(f"⚠️  Ошибка получения данных: {e}")
            else:
                print("❌ Дашборд недоступен")
        else:
            print("❌ Торговая система: ОСТАНОВЛЕНА")
    
    def run_interactive(self):
        """Интерактивный режим управления"""
        print("🎮 Интерактивное управление Paper Mode Variant B")
        print("=" * 50)
        
        while True:
            print("\nВыберите действие:")
            print("1. Запустить систему")
            print("2. Остановить систему")
            print("3. Показать статус")
            print("4. Запустить мониторинг")
            print("5. Открыть дашборд в браузере")
            print("6. Выход")
            
            choice = input("\nВведите номер (1-6): ").strip()
            
            if choice == "1":
                self.start_system()
            elif choice == "2":
                self.stop_system()
            elif choice == "3":
                self.show_status()
            elif choice == "4":
                self.start_monitor()
            elif choice == "5":
                dashboard_url = self.get_dashboard_url()
                if dashboard_url:
                    print(f"🌐 Открываю дашборд: {dashboard_url}")
                    try:
                        # Для macOS
                        subprocess.run(["open", dashboard_url], check=True)
                    except:
                        try:
                            # Для Linux
                            subprocess.run(["xdg-open", dashboard_url], check=True)
                        except:
                            try:
                                # Для Windows
                                subprocess.run(["start", dashboard_url], shell=True, check=True)
                            except:
                                print(f"❌ Не удалось открыть браузер автоматически")
                                print(f"   Откройте вручную: {dashboard_url}")
                else:
                    print("❌ Дашборд недоступен")
            elif choice == "6":
                print("👋 До свидания!")
                self.stop_system()
                break
            else:
                print("❌ Неверный выбор")

def main():
    """Главная функция"""
    controller = PaperModeController()
    
    # Обработчик сигналов для корректного завершения
    def signal_handler(sig, frame):
        print("\n🛑 Получен сигнал завершения...")
        controller.stop_system()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    if len(sys.argv) > 1:
        command = sys.argv[1].lower()
        
        if command == "start":
            controller.start_system()
        elif command == "stop":
            controller.stop_system()
        elif command == "status":
            controller.show_status()
        elif command == "monitor":
            controller.start_monitor()
        elif command == "browser":
            dashboard_url = controller.get_dashboard_url()
            if dashboard_url:
                print(f"🌐 Открываю дашборд: {dashboard_url}")
                try:
                    subprocess.run(["open", dashboard_url], check=True)
                except:
                    try:
                        subprocess.run(["xdg-open", dashboard_url], check=True)
                    except:
                        try:
                            subprocess.run(["start", dashboard_url], shell=True, check=True)
                        except:
                            print(f"❌ Не удалось открыть браузер автоматически")
                            print(f"   Откройте вручную: {dashboard_url}")
            else:
                print("❌ Дашборд недоступен")
        else:
            print("❌ Неизвестная команда")
            print("Доступные команды: start, stop, status, monitor, browser")
    else:
        controller.run_interactive()

if __name__ == "__main__":
    main()
