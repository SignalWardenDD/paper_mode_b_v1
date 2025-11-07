#!/usr/bin/env python3
"""
Скрипт для сохранения текущей статистики из работающей системы через API дашборда.
Используйте перед перезапуском системы.
"""

import requests
import json
from datetime import datetime

def save_current_stats():
    """Сохраняет текущую статистику через API дашборда"""
    
    try:
        # Получаем все данные через API
        base_url = "http://127.0.0.1:7755/api"
        
        print("📡 Получаю данные из дашборда...")
        
        stats = requests.get(f"{base_url}/stats", timeout=10).json()
        by_dir = requests.get(f"{base_url}/by_direction", timeout=10).json()
        by_sym = requests.get(f"{base_url}/by_symbol", timeout=10).json()
        trades = requests.get(f"{base_url}/trades", timeout=10).json()
        logs = requests.get(f"{base_url}/logs", timeout=10).json()
        positions = requests.get(f"{base_url}/positions", timeout=10).json()
        
        # Преобразуем позиции в формат для сохранения
        positions_data = []
        for p in positions:
            positions_data.append({
                "symbol": p["symbol"],
                "side": p["side"],
                "entry": float(p["entry"]),
                "sl": float(p["sl"]),
                "qty": float(p["qty"]),
                "open_fee": 0.0,  # не сохраняется в API
                "realized_pnl_usdt": 0.0,  # не сохраняется в API
                "opened_at": p["opened_at"],
                "tp1_hit": bool(p.get("tp1_hit", False)),
                "tp2_hit": bool(p.get("tp2_hit", False)),
                "tp1_price": None,  # не сохраняется в API, будет пересчитано
                "tp2_price": None,  # не сохраняется в API, будет пересчитано
            })
        
        snapshot = {
            "timestamp": datetime.now().isoformat(),
            "trades": trades,
            "logs": logs,
            "stats_total": stats,
            "stats_by_direction": by_dir,
            "stats_by_symbol": by_sym,
            "positions": positions_data
        }
        
        # Сохраняем в snapshot_stats.json
        with open('snapshot_stats.json', 'w', encoding='utf-8') as f:
            json.dump(snapshot, f, indent=2, ensure_ascii=False)
        
        print("\n✅ Статистика сохранена в snapshot_stats.json")
        print(f"\n📈 Сводка:")
        print(f"   Trades: {len(trades)}")
        print(f"   Wins: {stats.get('wins', 0)} / Losses: {stats.get('losses', 0)}")
        print(f"   Winrate: {stats.get('winrate', 0):.1f}%")
        print(f"   PF: {stats.get('pf', 0):.2f}")
        print(f"   PNL: {stats.get('pnl_usdt', 0):.2f} USDT")
        print(f"   Логов: {len(logs)}")
        print(f"   Позиций: {len(positions)}")
        
        return True
        
    except requests.exceptions.RequestException as e:
        print(f"❌ Ошибка подключения к дашборду: {e}")
        print("   Убедитесь, что система запущена и дашборд доступен на порту 7755")
        return False
    except Exception as e:
        print(f"❌ Ошибка сохранения: {e}")
        return False

if __name__ == "__main__":
    save_current_stats()

