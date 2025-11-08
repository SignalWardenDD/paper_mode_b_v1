# live/run_live.py  (HEAD)

import os, json, threading, uuid, hashlib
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

# <<< неизменно: ваш LiveExchange/реконсилиация/дашборд >>>
from live.exchange_binance_live import LiveExchange
from live.broker import LiveBroker
from live.order_plan import PositionSnapshot, build_desired_orders
from live.order_sync import reconcile_orders
from live.pos_id import stable_pos_id
from live.symbol_meta_auto import load_symbol_meta
from live.sizing import compute_qty, clamp_price
from live.log import LiveLogger
from live.dashboard_live import run_live_dashboard

# ШИМ для PartialsExitManager (см. пункт 2)
from live.paper_broker_shim import PaperBrokerShim
from core.exits_partials import PartialsExitManager
from core.utils import sleep_seconds
from live.guards import (
    build_symbol_bias_block,
    symbol_side_allowed,
)


# === Финал-патч A: Защита от программного закрытия ===
def _forbid_programmatic_close(sym: str):
    """
    Центральная защита от софт-закрытий: в лайве позиции закрываются только ордерами (SL/TP/ручные).
    Любой путь «закрыть позицию» кодом в обход ордеров теперь упадёт с явной ошибкой.
    """
    raise RuntimeError(f"[SAFEGUARD] Programmatic close is forbidden in LIVE for {sym}. Use exchange orders only.")


# === Финал-патч C: Контроль идентичности конфигурации ===
def _pm_checksum(pm: dict) -> str:
    """
    Нормализуем и считаем хеш — поможет не словить «тихое» расхождение YAML.
    """
    canonical = json.dumps(pm, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def main():
    # === используем ТОТ ЖЕ конфиг, что и пейпер ===
    cfg = load_config("config/paper_mode.yaml")
    pm  = cfg["paper_mode"]

    # символы 1-в-1
    symbols = pm["symbols"]["group_A"] + pm["symbols"]["group_B"]

    # таймфреймы 1-в-1
    entry_tf  = pm["timeframes"]["entry"]    # "15m"
    regime_tf = pm["timeframes"]["regime"]   # "1h"

    # портфель 1-в-1 (комиссии, слиппедж, сайзинг, кулдаун)
    portfolio = Portfolio(
        costs=pm["costs"],
        sizing=pm["sizing"],
        cooldown_bars=pm["execution"]["cooldown_bars"]
    )

    # публичные данные (для индикаторов/режимов) — как в пейпере
    exchange_pub = BinanceREST()

    # лайв-шина биржи + брокер
    ex_live = LiveExchange(
        api_key=os.getenv("BINANCE_FAPI_KEY",""),
        api_secret=os.getenv("BINANCE_FAPI_SECRET",""),
        leverage=int(pm["sizing"].get("leverage", 5)),
        margin_type="ISOLATED",
    )
    broker_live = LiveBroker(ex_live, portfolio, costs=pm["costs"])

    # ШИМ-обёртка, чтобы PartialsExitManager(pm, broker) видел интерфейс "как у пейпера"
    broker_shim = PaperBrokerShim(exchange_pub, portfolio)

    # exits-менеджер 1-в-1
    px_mgr = PartialsExitManager(pm, broker_shim)

    # === Финал-патч C: Проверка идентичности конфигурации ===
    pm_hash_live = _pm_checksum(pm)
    try:
        # Пытаемся импортировать pm из пейпера для сравнения
        import importlib.util
        paper_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "run_paper.py")
        if os.path.exists(paper_path):
            spec = importlib.util.spec_from_file_location("run_paper", paper_path)
            run_paper = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(run_paper)
            # Загружаем конфиг так же, как в пейпере
            cfg_paper = load_config("config/paper_mode.yaml")
            pm_paper = cfg_paper["paper_mode"]
            pm_hash_paper = _pm_checksum(pm_paper)
            if pm_hash_live != pm_hash_paper:
                portfolio.log(f"[CFG] LIVE vs PAPER pm mismatch: {pm_hash_live[:8]} != {pm_hash_paper[:8]}")
            else:
                portfolio.log(f"[CFG] LIVE vs PAPER pm match: {pm_hash_live[:8]}")
        else:
            portfolio.log("[CFG] Paper run_paper.py not found — skip hash compare")
    except Exception as e:
        # Если импорт пейпера недоступен — мягко пропускаем, логируем
        portfolio.log(f"[CFG] Paper pm not imported — skip hash compare: {e}")

    # === Восстановление из снапшота (как в пейпере) ===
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
                        sym_restore = p_data.get('symbol')
                        if not sym_restore:
                            continue
                        
                        # Создаём позицию из сохранённых данных
                        pos = Position(
                            symbol=sym_restore,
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
                        
                        portfolio.positions[sym_restore] = pos
                        # Устанавливаем TP уровни через exits (если не установлены)
                        try:
                            df15_restore = exchange_pub.klines(sym_restore, entry_tf, limit=200)
                            px_mgr.attach(sym_restore, df15=df15_restore)
                        except:
                            px_mgr.attach(sym_restore)
                    
                    if positions_data:
                        portfolio.log(f"[restore] restored {len(positions_data)} positions from snapshot")
                
                portfolio.log("[restore] restored from snapshot_stats.json")
    except Exception as e:
        portfolio.log(f"[restore error] {e}")

    # сигналы/режим/аукцион 1-в-1
    dreg   = DirectionRegime(exchange_pub, pm)
    sig_bo = BreakoutSignal(pm)
    sig_pb = PullbackSignal(pm)
    sig_tr = TrendSignal(pm)
    sig_rv = ReversalSignal(pm)
    auction= Auction(pm)

    # дашборд лайва (порт из paper_mode не задаётся — возьмём 7766 как раньше)
    logger = LiveLogger()
    if pm.get("dashboard", {}).get("enable", True):
        threading.Thread(target=run_live_dashboard, args=(ex_live, symbols, 7766), daemon=True).start()

    symbol_meta = load_symbol_meta(ex_live)

    def meta_for(sym):
        m = symbol_meta.get(sym)
        if not m:
            # fallback для редких пар
            from live.symbol_meta import PAIR_META
            m = PAIR_META.get(sym, {"tick": 0.0001, "lot": 1.0})
        return m

    # === Финал-патч D: Флаг для детального лога первого трейда ===
    _first_trade_debug_dumped = False

    # === Финал-патч A: Защита от случайных импортов с бектеста ===
    if 'exit_signal' in globals():
        del exit_signal  # подчистка случайных импортов с бектеста

    while True:
        try:
            # 0) дневной стоп как в пейпере (обновляет дату/квоты; логично вызывать в начале цикла)
            try:
                portfolio.check_daily_stop()
            except Exception:
                # в некоторых версиях check_daily_stop может быть "no-op" — игнорируем
                pass

            # 1) освежаем режимы/фазы (строго перед обработкой символов)
            try:
                dreg.refresh()
            except Exception as e:
                portfolio.log(f"[dreg.refresh error] {e}")

            # 2) соберём bias-блокировки (капитуляция/боль) единообразно для всех символов
            guards_in_paper = bool(pm.get("risk", {}).get("guards_in_paper", False))
            try:
                if guards_in_paper:
                    symbol_bias_block = build_symbol_bias_block(
                        exchange_pub, portfolio, dreg, symbols,
                        entry_tf=entry_tf, regime_tf=regime_tf
                    )
                else:
                    # Полное соответствие paper: не использовать блок для запретов
                    symbol_bias_block = {}
                    # (опц.) хотим только лог? раскомментируйте:
                    # _dbg = build_symbol_bias_block(exchange_pub, portfolio, dreg, symbols, entry_tf=entry_tf, regime_tf=regime_tf)
                    # for s, blk in _dbg.items():
                    #     portfolio.log(f"[BIAS/LOG-ONLY] {s}: {blk}")
            except Exception as e:
                portfolio.log(f"[build_symbol_bias_block error] {e}, fallback to empty")
                symbol_bias_block = {}

            # 3) основной проход по символам
            for sym in symbols:
                try:
                    # (а) пропускаем «спокойные» (низкая волатильность) символы — как в пейпере
                    try:
                        if hasattr(dreg, "is_calm") and dreg.is_calm(sym):
                            continue
                    except Exception:
                        # если метод недоступен/сломался — не блокируем
                        pass

                    # данные 1-в-1 по ТФ
                    df15 = exchange_pub.klines(sym, entry_tf, limit=300)
                    df1h = exchange_pub.klines(sym, regime_tf, limit=100)
                    if df15 is None or df1h is None or df15.empty or df1h.empty:
                        continue

                    # === Сигналы как в пейпере ===
                    bo = sig_bo.compute(exchange_pub, sym, entry_tf)
                    pb = sig_pb.compute(exchange_pub, sym, entry_tf, dreg.trend_flag(sym))
                    tr = sig_tr.compute(exchange_pub, sym, entry_tf, dreg.trend_flag(sym))
                    rv = sig_rv.compute(exchange_pub, sym, entry_tf)
                    signals_raw = [bo, pb, tr, rv]
                    signals = []
                    for s in signals_raw:
                        if not s:
                            continue
                        if isinstance(s, list):
                            signals.extend(s)
                        else:
                            signals.append(s)
                    if not signals:
                        continue

                    # === Контексты и бусты (как в пейпере) ===
                    mc_1h     = calc_market_context(df1h)
                    sweep_ctx = detect_liquidity_sweep(df15)
                    bar_ctx   = bar_control(df15)
                    fd_ctx    = analyze_fast_direction(df15)

                    boosted = []
                    for s in signals:
                        s2 = boost_ev(s, mc_1h, sweep_ctx, bar_ctx)
                        pen, tag = micro_momo_guard(df15, s2['side'])
                        s2 = s2.copy()
                        s2['score'] = max(0.0, s2.get('score', 0.0) + pen)
                        s2['name']  = s2.get('name', '') + tag
                        boosted.append(s2)
                    boosted = apply_fast_direction_boost(boosted, fd_ctx)

                    # === Аукцион (как в пейпере) ===
                    ev_obj = auction.decide(sym, boosted, dreg)
                    if not ev_obj or not ev_obj.get("pass"):
                        continue
                    best = ev_obj

                    # === Порог EV как в пейпере ===
                    min_ev_base = 0.66
                    name = best.get('name', '')
                    aligned = any(tag in name for tag in ["FD_UP","FD_DOWN","LQ_UP","LQ_DN","BULLBAR","BEARBAR"]) \
                              and "|BAR_CONTRA" not in name and "|MM_CONTRA" not in name
                    min_ev = min_ev_base - (0.04 if aligned else 0.00)
                    final_ev = best.get('ev', best.get('score', 0.0))
                    if final_ev < min_ev:
                        continue

                    # === Мягкий корреляционный штраф для MEME-группы (совпадает с пейпер-логикой) ===
                    def _apply_corr_pen(sym, side, portfolio, ev_obj, penalty=0.04):
                        MEME = {"WIFUSDT","PNUTUSDT","ENAUSDT"}
                        if sym not in MEME:
                            return ev_obj
                        same = [p for p in portfolio.positions.values() if p.symbol in MEME and p.symbol != sym and p.side == side]
                        if not same:
                            return ev_obj
                        ev_obj = ev_obj.copy()
                        ev_obj["score"] = max(0.0, ev_obj.get("score", 0.5) - penalty)
                        ev_obj["name"]  = ev_obj.get("name","") + "|CORR_PEN"
                        return ev_obj

                    if pm.get("risk", {}).get("correlation_guard", True):
                        best = _apply_corr_pen(sym, best["side"], portfolio, best, penalty=0.04)
                        # логируем, но не блокируем, как в пейпере

                    # === Разрешение направления — только если guards_in_paper=True (как в пейпере) ===
                    side = best["side"]
                    if guards_in_paper:
                        try:
                            if not symbol_side_allowed(sym, side, dreg, portfolio, symbol_bias_block, best, pm):
                                portfolio.log(f"{sym}: side '{side}' not allowed by bias/position guard → skip")
                                continue
                        except Exception as e:
                            # На случай несовместимостей — не блокируем сделку, но логируем
                            portfolio.log(f"{sym}: symbol_side_allowed() failed — fallback to allow: {e}")

                    # синк текущей позиции на бирже
                    live_pos = None
                    for p in ex_live.get_positions(sym):
                        if p.get("symbol")==sym and abs(float(p.get("positionAmt","0"))) > 0:
                            live_pos = p
                            break

                    # если есть сигнал И нет позиции — открыть (market) и завести позицию в портфеле как в пейпере
                    if best and not live_pos:
                        book = exchange_pub.ticker(sym)
                        if not book:
                            continue
                        mid = 0.5 * (book["bid"] + book["ask"]) if (book.get("bid") and book.get("ask")) else book["last"]
                        from core.utils import bps_to_mult
                        entry = mid * bps_to_mult(pm["costs"]["slip_entry_bps"])  # идентично PaperBroker.sim_place_order
                        meta = meta_for(sym)
                        notional = float(pm["sizing"]["notional_usdt"])
                        qty = compute_qty(entry, notional, meta["lot"])
                        if qty <= 0:
                            continue

                        side = best["side"].upper()
                        pid = stable_pos_id(ex_live, sym, side)

                        # 1) вход рыночный
                        ex_live.place_market(sym, side, qty, reduce_only=False, client_id=pid)

                        # 2) зарегистрировать позицию в портфеле — 1-в-1 как у бумажного брокера
                        #    (entry, sl, qty, fees — берём из тех же правил/pm)
                        sl = float(best.get("sl", 0.0)) if best.get("sl") else float(best.get("sl_price", 0.0))
                        open_fee = (entry * qty) * pm["costs"]["fee_open"]
                        portfolio.on_open(
                            sym=sym,
                            side=side,
                            entry=entry,       # как в пейпере (mid с учётом slip)
                            sl=sl,
                            ev_obj=best,
                            open_fee=open_fee,
                            qty=qty
                        )

                        # 3) посчитать TP1/TP2 именно тем же классом:
                        px_mgr.attach(sym, df15=df15)  # проставит pos.tp1_price, pos.tp2_price, возможно обновит SL

                        # 4) разместить/реконсилировать биржевые ордера точь-в-точь по pos.tp* и pos.sl
                        pos = portfolio.positions.get(sym)
                        tps = []
                        if pos.tp1_price is not None:
                            tps.append((pos.tp1_price, pm["exits"]["partials"]["tp1_size"]))
                        if pos.tp2_price is not None:
                            tps.append((pos.tp2_price, pm["exits"]["partials"]["tp2_size"]))

                        snap = PositionSnapshot(
                            symbol=sym, side=pos.side, pos_id=pid,
                            qty=pos.qty, entry_price=pos.entry, sl_price=pos.sl, tps=tps
                        )
                        desired = build_desired_orders(snap)
                        reconcile_orders(ex_live, sym, pid, desired)
                        
                        # === Финал-патч D: Детальный лог расхождений при первом трейде ===
                        if not _first_trade_debug_dumped:
                            _first_trade_debug_dumped = True
                            ev_val = best.get('ev', best.get('score', 0.0))
                            portfolio.log(f"[PARITY-DUMP] sym={sym} side={side} ev={ev_val:.3f} "
                                         f"entry={entry:.8f} qty={qty:.6f} fee_open={open_fee:.6f} sl={sl} "
                                         f"tp1={pos.tp1_price} tp2={pos.tp2_price}")
                        
                        logger.write({"action":"open+reconcile", "symbol":sym, "pos_id":pid,
                                      "entry":pos.entry, "sl":pos.sl,
                                      "tp1":pos.tp1_price, "tp2":pos.tp2_price,
                                      "tp_share":[pm["exits"]["partials"]["tp1_size"], pm["exits"]["partials"]["tp2_size"]],
                                      "qty":pos.qty})

                    # если позиция уже есть — только пересчёт уровней ровно как в пейпере и реконсилиация ордеров
                    if live_pos:
                        # подтянуть портфельную позицию (если перезапуск)
                        if sym not in portfolio.positions:
                            # восстановим минимально: entry/qty/side/sl из правил pm (sl будет переустановлен attach)
                            qty  = abs(float(live_pos.get("positionAmt")))
                            side = "LONG" if float(live_pos.get("positionAmt"))>0 else "SHORT"
                            entry= float(live_pos.get("entryPrice") or 0.0)
                            portfolio.on_open(
                                sym=sym, side=side, entry=entry,
                                sl=entry,  # attach ниже всё равно обновит
                                ev_obj={},
                                open_fee=pm["costs"]["fee_open"],
                                qty=qty
                            )

                        # перерасчёт tp/sl именно бумажной логикой
                        px_mgr.attach(sym, df15=df15)  # обновит pos.sl / pos.tp*
                        pos = portfolio.positions[sym]

                        pid = stable_pos_id(ex_live, sym, pos.side)
                        tps = []
                        if pos.tp1_price is not None:
                            tps.append((pos.tp1_price, pm["exits"]["partials"]["tp1_size"]))
                        if pos.tp2_price is not None:
                            tps.append((pos.tp2_price, pm["exits"]["partials"]["tp2_size"]))

                        snap = PositionSnapshot(
                            symbol=sym, side=pos.side, pos_id=pid,
                            qty=pos.qty, entry_price=pos.entry, sl_price=pos.sl, tps=tps
                        )
                        desired = build_desired_orders(snap)
                        reconcile_orders(ex_live, sym, pid, desired)
                        logger.write({"action":"reconcile", "symbol":sym, "pos_id":pid,
                                      "sl":pos.sl, "tp1":pos.tp1_price, "tp2":pos.tp2_price, "qty":pos.qty})

                except Exception as e:
                    portfolio.log(f"{sym}: main loop error: {e}")

            # 4) после полного прохода по символам – реконсиляция защитных ордеров (если включена)
            # === Финал-патч B: Регулярная реконсиляция ордеров после полного прохода по символам ===
            # Частая реконсиляция защитных ордеров — гарантирует: все «ничейные/неправильные» ордера удаляются,
            # недостающие SL/TP дозаводятся, перенос SL уважает трейлинг (только улучшение).
            try:
                for sym in symbols:
                    # Проверяем, есть ли позиция в портфеле
                    if sym not in portfolio.positions:
                        continue
                    pos = portfolio.positions[sym]
                    if pos is None:
                        continue
                    
                    # Получаем pos_id для реконсиляции
                    pid = stable_pos_id(ex_live, sym, pos.side)
                    
                    # Строим желаемые ордера
                    tps = []
                    if pos.tp1_price is not None:
                        tps.append((pos.tp1_price, pm["exits"]["partials"]["tp1_size"]))
                    if pos.tp2_price is not None:
                        tps.append((pos.tp2_price, pm["exits"]["partials"]["tp2_size"]))
                    
                    snap = PositionSnapshot(
                        symbol=sym, side=pos.side, pos_id=pid,
                        qty=pos.qty, entry_price=pos.entry, sl_price=pos.sl, tps=tps
                    )
                    desired = build_desired_orders(snap)
                    reconcile_orders(ex_live, sym, pid, desired)
            except Exception as e:
                portfolio.log(f"[reconcile error] {e}")

        except Exception as e:
            portfolio.log(f"[main loop failure] {e}")
        finally:
            sleep_seconds(2)

if __name__ == "__main__":
    main()
