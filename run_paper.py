from core.config import load_config
from core.exchange_binance import BinanceREST
from core.portfolio import Portfolio
from core.regime import DirectionRegime
from core.signals_breakout import BreakoutSignal
from core.signals_pullback import PullbackSignal
from core.signals_trend import TrendSignal
from core.signals_reversal import ReversalSignal
from core.auction import Auction
from core.market_context import calc_market_context
from core.liquidity_sweep import detect_liquidity_sweep
from core.bar_control import bar_control
from core.ev_booster import boost_ev
from core.fast_direction import analyze_fast_direction, apply_fast_direction_boost
from core.micro_momo import micro_momo_guard
from core.paper_broker import PaperBroker
from core.exits_partials import PartialsExitManager
from core.dashboard import run_dashboard
from core.utils import now_utc, sleep_seconds

import threading
import json, os
import datetime


# ========== Helpers for market behavior ==========

def recent_direction_pain_for_symbol(portfolio, sym: str, side: str,
                                     lookback_trades: int = 2,
                                     max_age_minutes: int = 20) -> bool:
    """
    Если по конкретному символу подряд несколько последних сделок в данном направлении
    ('SHORT' или 'LONG') закрылись в минус (R<0) недавно -> True.
    """
    closes = [
        t for t in portfolio.trades
        if t.get("type") == "CLOSE"
        and t.get("side") == side
        and t.get("symbol") == sym
    ]
    if len(closes) < lookback_trades:
        return False
    last_n = closes[-lookback_trades:]
    if not all((tr.get("R", 0) < 0) for tr in last_n):
        return False
    now_dt = now_utc()
    for tr in last_n:
        try:
            t_time = datetime.datetime.fromisoformat(tr.get("time"))
        except Exception:
            return False
        age_min = (now_dt - t_time).total_seconds() / 60.0
        if age_min > max_age_minutes:
            return False
    return True


def count_open_by_side(portfolio):
    long_cnt = 0
    short_cnt = 0
    for p in portfolio.positions.values():
        if p.side == "LONG":
            long_cnt += 1
        else:
            short_cnt += 1
    return long_cnt, short_cnt


def detect_capitulation_reversal(exchange, sym: str,
                                 lookback_minutes: int = 180,
                                 drop_pct: float = 0.20,
                                 bounce_pct: float = 0.10) -> bool:
    """
    Детектор капитуляции вниз + быстрого выкупа.
    - Смотрим последние X минут (по 15m таймфрейму)
    - Если был пролив вниз > drop_pct (20%) от локального хая к лою,
    - И сейчас цена отскочила >= bounce_pct (10%) от лоя,
    -> Произошла капитуляция + выкуп (как на VET после дампа).
    """
    try:
        df = exchange.klines(sym, "15m", limit=40)
        if df is None or len(df) < 10:
            return False

        # Берём хвост за lookback_minutes (например 180 мин = 12 свечей 15m)
        bars_needed = max(2, lookback_minutes // 15)
        recent = df.iloc[-bars_needed:]

        local_high = recent["high"].max()
        local_low = recent["low"].min()
        last_close = recent["close"].iloc[-1]

        if local_high <= 0:
            return False

        drop = (local_high - local_low) / local_high  # процент падения
        bounce = (last_close - local_low) / local_low if local_low > 0 else 0.0

        # Капитуляция + быстрый выкуп
        if drop >= drop_pct and bounce >= bounce_pct:
            return True
    except Exception:
        pass
    return False


def detect_blowoff_top(exchange, sym: str,
                       lookback_minutes: int = 180,
                       pump_pct: float = 0.20,
                       drop_pct: float = 0.10) -> bool:
    """
    Обратный сценарий капитуляции: blowoff top.
    Если был памп вверх > pump_pct и затем обвал >= drop_pct,
    значит произошёл 'blowoff top' (разгрузка вверх).
    """
    try:
        df = exchange.klines(sym, "15m", limit=40)
        if df is None or len(df) < 10:
            return False

        bars_needed = max(2, lookback_minutes // 15)
        recent = df.iloc[-bars_needed:]

        local_low = recent["low"].min()
        local_high = recent["high"].max()
        last_close = recent["close"].iloc[-1]

        if local_low <= 0:
            return False

        pump = (local_high - local_low) / local_low  # процент роста
        retrace = (local_high - last_close) / local_high if local_high > 0 else 0.0  # процент отката

        if pump >= pump_pct and retrace >= drop_pct:
            return True
    except Exception:
        pass
    return False


def acceptable_long_risk(ev_obj, max_risk_multiple=2.5):
    """
    Проверяем, что лонг не идиотский по риску.
    Допускаем лонг, только если (entry - sl) не дальше max_risk_multiple% от цены входа.
    """
    entry = ev_obj.get("entry_hint")
    sl_price = ev_obj.get("sl_price")
    side = ev_obj.get("side")

    if entry is None or sl_price is None or side != "LONG":
        return True  # для шорта не проверяем тут, или нет данных

    dist = entry - sl_price
    if dist <= 0:
        # странный SL (для LONG SL должен быть ниже entry)
        return True

    # если стоп слишком далеко относительно цены - плохой реверсный лонг
    risk_frac = dist / entry
    return (risk_frac * 100.0) <= max_risk_multiple


def acceptable_short_risk(ev_obj, max_risk_multiple=2.5):
    """
    Аналогично для шорта: проверяем, что стоп не слишком далеко вверх.
    """
    entry = ev_obj.get("entry_hint")
    sl_price = ev_obj.get("sl_price")
    side = ev_obj.get("side")

    if entry is None or sl_price is None or side != "SHORT":
        return True

    dist = sl_price - entry  # для SHORT SL выше entry
    if dist <= 0:
        return True

    risk_frac = dist / entry
    return (risk_frac * 100.0) <= max_risk_multiple


def correlated_guard(new_symbol: str, new_side: str, portfolio: Portfolio) -> bool:
    """
    Корреляционный фильтр для мемок: не открываем несколько позиций
    в одном направлении одновременно на коррелированных мемах.
    """
    MEME_GROUP = {"WIFUSDT", "PNUTUSDT", "ENAUSDT"}
    
    if new_symbol not in MEME_GROUP:
        return True  # не мем - пропускаем
    
    # Проверяем открытые позиции
    for pos in portfolio.positions.values():
        if pos.symbol in MEME_GROUP and pos.side == new_side:
            # Уже есть позиция в том же направлении на меме
            return False
    
    return True


def apply_correlation_penalty(sym, side, portfolio, ev_obj, penalty=0.04):
    """
    Мягкий корреляционный фильтр: вместо блокировки уменьшаем EV.
    """
    MEME_GROUP = {"WIFUSDT", "PNUTUSDT", "ENAUSDT"}
    
    if sym not in MEME_GROUP:
        return ev_obj
    
    # Проверяем есть ли активная "мемка" в том же направлении
    existing = [p for p in portfolio.positions.values() 
                if p.symbol != sym and p.symbol in MEME_GROUP and p.side == side]
    
    if existing:
        ev_obj = ev_obj.copy() if isinstance(ev_obj, dict) else ev_obj
        current_score = ev_obj.get("score", 0.5)
        ev_obj["score"] = max(0.0, current_score - penalty)
        ev_obj["name"] = ev_obj.get("name", "") + "|CORR_PEN"
    
    return ev_obj


def symbol_side_allowed(sym: str,
                        side: str,
                        dreg: DirectionRegime,
                        portfolio: Portfolio,
                        symbol_bias_block,
                        ev_obj,
                        pm,
                        max_same_side=999):
    """
    Главный фильтр разрешения направления.
    В PAPER режиме все лимиты отключены - только базовая проверка на открытые позиции по символу.
    """
    # В PAPER режиме убираем все лимиты:
    # - не ограничиваем количество позиций одного направления
    # - не блокируем по daily_R
    # - не блокируем по тренд-флагу
    # - не используем символ-блоки
    
    # Единственная проверка: не открываем вторую позицию по тому же символу
    # (это базовая логика, не лимит)
    if portfolio.has_open_position(sym):
        return False
    
    return True


# ========== Main loop ==========

def main():
    cfg = load_config("config/paper_mode.yaml")
    pm = cfg["paper_mode"]

    exchange = BinanceREST()
    portfolio = Portfolio(
        costs=pm["costs"],
        sizing=pm["sizing"],
        cooldown_bars=pm["execution"]["cooldown_bars"]
    )
    broker = PaperBroker(exchange, portfolio, costs=pm["costs"])

    dreg = DirectionRegime(exchange, pm)

    sig_bo = BreakoutSignal(pm)
    sig_pb = PullbackSignal(pm)
    sig_tr = TrendSignal(pm)
    sig_rev = ReversalSignal(pm)
    auction = Auction(pm)

    exits = PartialsExitManager(pm, broker)

    # dashboard
    threading.Thread(
        target=run_dashboard,
        args=(portfolio, broker, 7755, True),
        daemon=True
    ).start()

    symbols = pm["symbols"]["group_A"] + pm["symbols"]["group_B"]
    entry_tf = pm["timeframes"]["entry"]

    print("🚀 PaperMode Variant B – live loop started")
    print(f"📊 Мониторинг символов: {', '.join(symbols)}")

    cadence_sec = 5

    # попытка восстановить trades/logs/positions (если есть снапшот)
    try:
        if os.path.exists('snapshot_stats.json'):
            with open('snapshot_stats.json', 'r', encoding='utf-8') as f:
                snap = json.load(f)
            if isinstance(snap, dict):
                trades = snap.get('trades')
                logs = snap.get('logs')
                positions_data = snap.get('positions', [])
                
                if isinstance(trades, list):
                    portfolio.trades = trades
                if isinstance(logs, list):
                    portfolio.logs = logs[-2000:]
                
                # Восстанавливаем открытые позиции
                if isinstance(positions_data, list):
                    from core.portfolio import Position
                    from datetime import datetime
                    
                    for p_data in positions_data:
                        sym = p_data.get('symbol')
                        if not sym:
                            continue
                        
                        # Создаём позицию из сохранённых данных
                        pos = Position(
                            symbol=sym,
                            side=p_data.get('side'),
                            entry=float(p_data.get('entry', 0)),
                            sl=float(p_data.get('sl', 0)),
                            size_usdt=portfolio.sizing["notional_usdt"],
                            meta={},
                            tp1_hit=bool(p_data.get('tp1_hit', False)),
                            tp2_hit=bool(p_data.get('tp2_hit', False)),
                            qty=float(p_data.get('qty', 0)),
                            open_fee=float(p_data.get('open_fee', 0)),
                            realized_pnl_usdt=float(p_data.get('realized_pnl_usdt', 0)),
                            tp1_price=float(p_data['tp1_price']) if p_data.get('tp1_price') is not None else None,
                            tp2_price=float(p_data['tp2_price']) if p_data.get('tp2_price') is not None else None,
                        )
                        
                        # Восстанавливаем opened_at
                        if p_data.get('opened_at'):
                            try:
                                pos.opened_at = datetime.fromisoformat(p_data['opened_at'].replace('Z', '+00:00'))
                            except:
                                pass
                        
                        portfolio.positions[sym] = pos
                        # Устанавливаем TP уровни через exits (если не установлены)
                        exits.attach(sym)
                    
                    if positions_data:
                        portfolio.log(f"[restore] restored {len(positions_data)} positions from snapshot")
                
                portfolio.log("[restore] restored from snapshot_stats.json")
    except Exception as e:
        portfolio.log(f"[restore error] {e}")

    # локальные блокировки по символу:
    # "NO_SHORT": не шортить этот символ (готовься к лонгу)
    # "NO_LONG": не лонговать этот символ (готовься к шорту)
    symbol_bias_block = {}

    while True:
        loop_start = now_utc()
        try:
            # 1) обновляем режим/контекст
            dreg.refresh()

            # 2) менеджим открытые позиции: SL/TP1/TP2
            for sym in list(symbols):
                if portfolio.has_open_position(sym):
                    exits.manage(sym)

            # 3) обновляем символ-блоки направления
            # ВАЖНО: блокируем направление только если ОБА условия:
            # 1) структурный сигнал о капитуляции/откупе (движение закончилось)
            # 2) боль от убыточных сделок в этом направлении
            # Это защищает от запрета импульса, который еще работает
            for sym in symbols:
                # Кандидат на разворот вверх (капитуляция вниз + откуп):
                capit_up = detect_capitulation_reversal(exchange, sym)
                pain_short = recent_direction_pain_for_symbol(portfolio, sym, "SHORT")
                
                if capit_up and pain_short:
                    # Только если структура показывает "пролив закончился" 
                    # И мы уже чувствуем боль от убыточных шортов
                    symbol_bias_block[sym] = "NO_SHORT"
                    portfolio.log(f"[bias] {sym} -> NO_SHORT (capitulation+pain detected)")

                # Кандидат на разворот вниз (blowoff top + откат):
                blowoff_down = detect_blowoff_top(exchange, sym)
                pain_long = recent_direction_pain_for_symbol(portfolio, sym, "LONG")
                
                if blowoff_down and pain_long:
                    # Только если структура показывает "памп закончился"
                    # И мы уже чувствуем боль от убыточных лонгов
                    symbol_bias_block[sym] = "NO_LONG"
                    portfolio.log(f"[bias] {sym} -> NO_LONG (blowoff+pain detected)")

            # 4) открытие новых позиций
            for sym in symbols:
                if portfolio.has_open_position(sym):
                    continue
                if dreg.is_calm(sym):
                    continue

                # собираем модули сигналов
                bo = sig_bo.compute(exchange, sym, entry_tf)
                pb = sig_pb.compute(exchange, sym, entry_tf, dreg.trend_flag(sym))
                tr = sig_tr.compute(exchange, sym, entry_tf, dreg.trend_flag(sym))
                rev = sig_rev.compute(exchange, sym, entry_tf)  # reversal long сигнал

                # собираем все валидные сигналы (фильтруем None и расплющиваем списки)
                signals_raw = [bo, pb, tr, rev]
                signals = []
                for s in signals_raw:
                    if s is None:
                        continue
                    if isinstance(s, list):
                        signals.extend(s)
                    else:
                        signals.append(s)

                if not signals:
                    continue

                # 🔹 Буст EV на основе контекста (не блокируем, а приоритизируем)
                # Собираем контекст один раз для всех сигналов
                try:
                    df_15m = exchange.klines(sym, entry_tf, limit=300)  # больше данных для fast_direction
                    df_1h = exchange.klines(sym, "1h", limit=100)
                    
                    # Контекст для бустов
                    mc_1h = calc_market_context(df_1h)
                    sweep_ctx = detect_liquidity_sweep(df_15m)
                    bar_ctx = bar_control(df_15m)
                    
                    # НОВОЕ: Fast direction анализ
                    fast_ctx = analyze_fast_direction(df_15m)
                    
                    # Логируем контекст в терминал
                    bias_1h = mc_1h.get("bias_1h", "NEUTRAL")
                    sweep_type = sweep_ctx.sweep if sweep_ctx and hasattr(sweep_ctx, 'sweep') else "None"
                    control_type = bar_ctx.control if bar_ctx and hasattr(bar_ctx, 'control') else "NONE"
                    control_str = f"{bar_ctx.strength:.2f}" if bar_ctx and hasattr(bar_ctx, 'strength') else "0.00"
                    fast_bias = fast_ctx.bias if fast_ctx else "FLAT"
                    fast_score = fast_ctx.score if fast_ctx else 0.0
                    
                    print(f"\n📊 {sym} | 1h:{bias_1h:6s} | LQ:{sweep_type:8s} | BAR:{control_type:5s}({control_str}) | FD:{fast_bias:4s}({fast_score:+.2f})")
                    
                    # Применяем бусты ко всем сигналам
                    boosted_signals = []
                    for sig in signals:
                        ev_before = sig.get("score", 0.0)
                        boosted = boost_ev(sig, mc_1h, sweep_ctx, bar_ctx)
                        ev_after = boosted.get("score", 0.0)
                        boost_delta = ev_after - ev_before
                        
                        if abs(boost_delta) > 0.01:  # Логируем только существенные изменения
                            boost_sign = "+" if boost_delta > 0 else ""
                            print(f"   {boosted.get('side', '?'):5s} {boosted.get('name', 'unknown'):20s} "
                                  f"EV: {ev_before:.2f} → {ev_after:.2f} ({boost_sign}{boost_delta:.2f})")
                        
                        boosted_signals.append(boosted)
                    
                    # НОВОЕ: Применяем fast-direction приоритизацию
                    boosted_signals = apply_fast_direction_boost(boosted_signals, fast_ctx)
                    
                    # НОВОЕ: Применяем micro-momentum guard (штраф за вход против свежего импульса)
                    cands3 = []
                    for s in boosted_signals:
                        pen, tag = micro_momo_guard(df_15m, s['side'])
                        s2 = s.copy()
                        s2['score'] += pen
                        s2['name'] = s2.get('name', '') + tag
                        s2['score'] = max(0.0, s2['score'])  # не даём уйти в минус
                        cands3.append(s2)
                    
                    # Заменяем оригинальные сигналы на бустированные
                    signals = cands3
                except Exception as e:
                    portfolio.log(f"[ev_booster error] {sym}: {e}")
                    print(f"   ⚠️  Ошибка контекста: {e}")
                    # При ошибке продолжаем с оригинальными сигналами

                # аукцион решает, кто главный (теперь выбирает из бустированных сигналов)
                ev_obj = auction.decide(sym, signals, dreg)
                if not ev_obj or not ev_obj.get("pass"):
                    print(f"   ⏭️  Аукцион: нет проходных сигналов (EV < порог)")
                    continue
                
                # Логируем выбор аукциона в терминал
                final_ev = ev_obj.get("ev", ev_obj.get("score", 0.0))
                final_name = ev_obj.get("name", "unknown")
                print(f"   ✅ Аукцион выбрал: {ev_obj['side']:5s} EV={final_ev:.2f} ({final_name})")
                
                # Логируем если EV был существенно поднят/опущен
                boosted_ev = ev_obj.get("boosted_ev")
                if boosted_ev and boosted_ev != ev_obj.get("ev", 0):
                    portfolio.log(
                        f"[BOOST] {sym} {ev_obj['side']} EV={ev_obj.get('ev', 0):.2f}->{boosted_ev:.2f} "
                        f"({ev_obj.get('name', 'unknown')})"
                    )

                side = ev_obj["side"]          # "LONG" или "SHORT"
                sl_price = ev_obj["sl_price"]

                # Получаем entry_hint для оценки риска стопа
                # Используем из сигнала, если есть, иначе текущую цену
                entry_hint = ev_obj.get("entry_hint")
                if entry_hint is None:
                    try:
                        df_15m = exchange.klines(sym, entry_tf, limit=10)
                        entry_hint = float(df_15m["close"].iloc[-1]) if df_15m is not None and len(df_15m) > 0 else None
                    except Exception:
                        entry_hint = None

                ev_obj["entry_hint"] = entry_hint

                # проверяем можно ли в это направление в этой монете
                # В PAPER режиме не блокируем, только логируем
                guards_enabled = pm.get("risk", {}).get("guards_in_paper", False)
                if not guards_enabled:
                    # В paper режиме не блокируем, только логируем (если есть причина)
                    pass  # Пропускаем проверку, не блокируем
                elif not symbol_side_allowed(sym, side, dreg, portfolio, symbol_bias_block, ev_obj, pm):
                    print(f"   🚫 Risk guard: {side} блокирован для {sym}")
                    continue

                # проверяем корреляционный фильтр для мемок (мягкий штраф вместо блокировки)
                correlation_enabled = pm.get("risk", {}).get("correlation_guard", True)
                if correlation_enabled:
                    ev_obj = apply_correlation_penalty(sym, side, portfolio, ev_obj, penalty=0.04)
                    # Проверяем не упал ли EV ниже порога после штрафа
                    if ev_obj.get("score", 0.0) < 0.5:  # минимальный порог для прохождения
                        print(f"   ℹ️  Correlation penalty: {side} EV снижен до {ev_obj.get('score', 0.0):.2f} (мемка уже в той же стороне)")
                        # Не блокируем, но логируем
                
                # Динамический минимальный EV для входа
                min_ev_base = 0.66
                # Если кандидат помечен как по тренду (ищем теги) — порог мягче
                name = ev_obj.get('name', '')
                aligned = any(tag in name for tag in ["FD_UP", "FD_DOWN", "LQ_UP", "LQ_DN", "BULLBAR", "BEARBAR"]) and "|BAR_CONTRA" not in name and "|MM_CONTRA" not in name
                min_ev = min_ev_base - (0.04 if aligned else 0.00)
                
                final_ev = ev_obj.get("ev", ev_obj.get("score", 0.0))
                if final_ev < min_ev:
                    print(f"   ❌ Skip: EV {final_ev:.2f} < {min_ev:.2f} ({name})")
                    continue

                # исполняем вход (бумага)
                res = broker.sim_place_order(sym, side, dreg.group_of(sym))
                if not res:
                    print(f"   ⚠️  Брокер: ордер не размещён")
                    continue
                entry, qty, open_fee = res
                if entry is None:
                    print(f"   ⚠️  Брокер: entry=None")
                    continue

                portfolio.on_open(
                    sym,
                    side,
                    entry,
                    sl_price,
                    ev_obj,
                    open_fee=open_fee,
                    qty=qty
                )

                # Логируем успешное открытие
                risk_pct = abs((entry - sl_price) / entry * 100) if entry and sl_price else 0.0
                print(f"   🎯 ПОЗИЦИЯ ОТКРЫТА: {side} @ {entry:.4f} | SL: {sl_price:.4f} | Risk: {risk_pct:.2f}%")

                # задаём TP1/TP2 уровни (адаптивные, если включены в конфиге)
                # Используем df_15m который уже был получен для анализа контекста
                try:
                    df15_for_tp = exchange.klines(sym, entry_tf, limit=200)
                    exits.attach(sym, df15=df15_for_tp)
                except Exception:
                    # Fallback: attach сам получит df15 через exchange
                    exits.attach(sym)

            # 5) дневная метрика риска
            portfolio.check_daily_stop()
            
            # 6) периодическое автосохранение статистики (каждые 5 минут)
            if not hasattr(portfolio, '_last_save_time'):
                portfolio._last_save_time = loop_start
            
            elapsed_since_save = (loop_start - portfolio._last_save_time).total_seconds()
            if elapsed_since_save >= 300:  # 5 минут
                try:
                    # Сохраняем статистику
                    snapshot = {
                        "timestamp": loop_start.isoformat(),
                        "trades": portfolio.trades,
                        "logs": portfolio.logs[-2000:],
                        "positions": [
                            {
                                "symbol": p.symbol,
                                "side": p.side,
                                "entry": float(p.entry),
                                "sl": float(p.sl),
                                "qty": float(p.qty),
                                "open_fee": float(p.open_fee),
                                "realized_pnl_usdt": float(p.realized_pnl_usdt),
                                "opened_at": p.opened_at.isoformat(),
                                "tp1_hit": bool(p.tp1_hit),
                                "tp2_hit": bool(p.tp2_hit),
                                "tp1_price": float(p.tp1_price) if p.tp1_price is not None else None,
                                "tp2_price": float(p.tp2_price) if p.tp2_price is not None else None,
                            }
                            for p in portfolio.all_positions()
                        ]
                    }
                    
                    with open('snapshot_stats.json', 'w', encoding='utf-8') as f:
                        json.dump(snapshot, f, indent=2, ensure_ascii=False)
                    
                    portfolio._last_save_time = loop_start
                    portfolio.log(f"[autosave] saved {len(portfolio.trades)} trades, {len(portfolio.positions)} positions")
                except Exception as e:
                    portfolio.log(f"[autosave error] {e}")

        except KeyboardInterrupt:
            print("\n🛑 Остановка системы...")
            # Сохраняем статистику перед остановкой
            try:
                snapshot = {
                    "timestamp": now_utc().isoformat(),
                    "trades": portfolio.trades,
                    "logs": portfolio.logs[-2000:],
                    "positions": [
                        {
                            "symbol": p.symbol,
                            "side": p.side,
                            "entry": float(p.entry),
                            "sl": float(p.sl),
                            "qty": float(p.qty),
                            "open_fee": float(p.open_fee),
                            "realized_pnl_usdt": float(p.realized_pnl_usdt),
                            "opened_at": p.opened_at.isoformat(),
                            "tp1_hit": bool(p.tp1_hit),
                            "tp2_hit": bool(p.tp2_hit),
                            "tp1_price": float(p.tp1_price) if p.tp1_price is not None else None,
                            "tp2_price": float(p.tp2_price) if p.tp2_price is not None else None,
                        }
                        for p in portfolio.all_positions()
                    ]
                }
                
                with open('snapshot_stats.json', 'w', encoding='utf-8') as f:
                    json.dump(snapshot, f, indent=2, ensure_ascii=False)
                
                print(f"💾 Статистика сохранена: {len(portfolio.trades)} trades, {len(portfolio.positions)} positions")
            except Exception as e:
                print(f"⚠️  Ошибка сохранения статистики: {e}")
            break
        except Exception as e:
            portfolio.log(f"[loop error] {e}")
        finally:
            elapsed = (now_utc() - loop_start).total_seconds()
            sleep_seconds(max(1, cadence_sec - int(elapsed)))


if __name__ == "__main__":
    main()
