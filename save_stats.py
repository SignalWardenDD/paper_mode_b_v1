#!/usr/bin/env python3
"""
Скрипт для сохранения текущей статистики системы перед очисткой.
"""

import json
import os
from datetime import datetime
from core.portfolio import Portfolio
from core.config import load_config

def save_statistics():
    """Сохраняет текущую статистику в файл с временной меткой"""
    
    # Создаём временный портфолио для восстановления данных
    cfg = load_config("config/paper_mode.yaml")
    pm = cfg["paper_mode"]
    
    portfolio = Portfolio(
        costs=pm["costs"],
        sizing=pm["sizing"],
        cooldown_bars=pm["execution"]["cooldown_bars"]
    )
    
    # Попытка восстановить из существующего snapshot
    snapshot_file = "snapshot_stats.json"
    if os.path.exists(snapshot_file):
        try:
            with open(snapshot_file, 'r', encoding='utf-8') as f:
                snap = json.load(f)
            
            if isinstance(snap, dict):
                trades = snap.get('trades', [])
                logs = snap.get('logs', [])
                
                if isinstance(trades, list):
                    portfolio.trades = trades
                if isinstance(logs, list):
                    portfolio.logs = logs
                
                print(f"✅ Загружено из {snapshot_file}:")
                print(f"   Trades: {len(trades)}")
                print(f"   Logs: {len(logs)}")
        
        except Exception as e:
            print(f"⚠️  Ошибка загрузки snapshot: {e}")
            return
    
    # Собираем статистику
    stats_total = portfolio.stats_total()
    stats_by_dir = portfolio.stats_by_direction()
    stats_by_sym = portfolio.stats_by_symbol()
    
    snapshot = {
        "timestamp": datetime.now().isoformat(),
        "trades": portfolio.trades,
        "logs": portfolio.logs[-2000:],  # последние 2000 логов
        "stats_total": stats_total,
        "stats_by_direction": stats_by_dir,
        "stats_by_symbol": stats_by_sym,
        "positions": [
            {
                "symbol": p.symbol,
                "side": p.side,
                "entry": float(p.entry),
                "sl": float(p.sl),
                "qty": float(p.qty),
                "opened_at": p.opened_at.isoformat(),
                "tp1_price": float(p.tp1_price) if p.tp1_price else None,
                "tp2_price": float(p.tp2_price) if p.tp2_price else None,
            }
            for p in portfolio.all_positions()
        ]
    }
    
    # Сохраняем с временной меткой
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = f"snapshot_stats_backup_{timestamp}.json"
    
    with open(backup_file, 'w', encoding='utf-8') as f:
        json.dump(snapshot, f, indent=2, ensure_ascii=False)
    
    print(f"\n📊 Статистика сохранена в {backup_file}")
    print(f"\n📈 Сводка:")
    print(f"   Trades: {stats_total.get('trades', 0)}")
    print(f"   Wins: {stats_total.get('wins', 0)} / Losses: {stats_total.get('losses', 0)}")
    print(f"   Winrate: {stats_total.get('winrate', 0):.1f}%")
    print(f"   PF: {stats_total.get('pf', 0):.2f}")
    print(f"   PNL: {stats_total.get('pnl_usdt', 0):.2f} USDT")
    print(f"   Логов: {len(portfolio.logs)}")
    print(f"   Позиций: {len(portfolio.positions)}")
    
    return backup_file

if __name__ == "__main__":
    save_statistics()

