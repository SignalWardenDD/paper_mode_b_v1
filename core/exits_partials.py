from .paper_broker import PaperBroker
from .risk import compute_adaptive_tp_r

class PartialsExitManager:
    def __init__(self, pm, broker: PaperBroker):
        self.pm = pm
        self.broker = broker
        self.tp1_R = pm["exits"]["partials"]["tp1_R"]
        self.tp2_R = pm["exits"]["partials"]["tp2_R"]
        self.tp1_size = pm["exits"]["partials"]["tp1_size"]
        self.tp2_size = pm["exits"]["partials"]["tp2_size"]
        self.post_ch_atr = pm["exits"]["partials"]["post_tp_chandelier_atr"]
        self.cent_guard = pm["exits"]["cent_guard"]
        self.tp_cfg = pm.get("risk", {}).get("tp", {})

    def attach(self, sym: str, df15=None):
        """
        Вычисляет и устанавливает TP уровни для позиции.
        Использует адаптивные TP если включены в конфиге, иначе фиксированные.
        
        Args:
            sym: символ позиции
            df15: опциональный DataFrame с 15m данными (для адаптивных TP)
        """
        port = self.broker.portfolio
        pos = port.positions.get(sym)
        if not pos:
            return
        
        r_price = abs(pos.entry - pos.sl)
        if r_price <= 0:
            return
        
        # Проверяем, включена ли адаптация TP
        adapt_enabled = self.tp_cfg.get("adapt", {}).get("enabled", False) if self.tp_cfg else False
        
        if adapt_enabled:
            # Адаптивные TP на основе свингов и ATR
            # Если df15 не передан, пытаемся получить его через exchange
            if df15 is None:
                try:
                    entry_tf = self.pm.get("timeframes", {}).get("entry", "15m")
                    df15 = self.broker.ex.klines(sym, entry_tf, limit=200)
                except Exception:
                    df15 = None
            
            if df15 is not None and len(df15) >= 50:
                # Используем адаптивные TP
                tp1_r, tp2_r = compute_adaptive_tp_r(pos.entry, pos.sl, pos.side, df15, self.tp_cfg)
            else:
                # Fallback на фиксированные TP если данных недостаточно
                tp1_r = self.tp1_R
                tp2_r = self.tp2_R
        else:
            # Фиксированные TP (как раньше)
            tp1_r = self.tp1_R
            tp2_r = self.tp2_R
        
        # Вычисляем цены TP на основе R-мультипликаторов
        if pos.side == "LONG":
            pos.tp1_price = pos.entry + tp1_r * r_price
            pos.tp2_price = pos.entry + tp2_r * r_price
        else:  # SHORT
            pos.tp1_price = pos.entry - tp1_r * r_price
            pos.tp2_price = pos.entry - tp2_r * r_price

    def manage(self, sym: str):
        port = self.broker.portfolio
        pos = port.positions.get(sym)
        if not pos:
            return
        
        # Убеждаемся, что TP уровни установлены (для позиций, открытых до исправления)
        if pos.tp1_price is None or pos.tp2_price is None:
            self.attach(sym)
        
        last = self.broker.last_trade(sym)
        if last is None:
            return

        # --- SL (order price) ---
        if (pos.side == "LONG" and last <= pos.sl) or (pos.side == "SHORT" and last >= pos.sl):
            port.on_close(sym, pos.sl, reason="SL")
            return

        # --- TP1 (order price) ---
        if (not pos.tp1_hit) and pos.tp1_price is not None:
            if (pos.side == "LONG" and last >= pos.tp1_price) or (pos.side == "SHORT" and last <= pos.tp1_price):
                pos.tp1_hit = True
                # close partial size
                port.close_partial(sym, pos.tp1_price, self.tp1_size, reason="TP1")
                # move SL to BE for the remainder
                if pos.side == "LONG":
                    pos.sl = max(pos.sl, pos.entry)  # BE
                else:
                    pos.sl = min(pos.sl, pos.entry)

        # --- TP2 (order price) ---
        if (not pos.tp2_hit) and pos.tp2_price is not None:
            if (pos.side == "LONG" and last >= pos.tp2_price) or (pos.side == "SHORT" and last <= pos.tp2_price):
                pos.tp2_hit = True
                port.on_close(sym, pos.tp2_price, reason="TP2")
                return

        # --- Cent guard: move SL forward as absolute USDT lock ---
        if self.cent_guard.get("enabled", False):
            # unrealized PnL of REMAINING qty
            px = last
            upnl = (px - pos.entry) * pos.qty if pos.side == "LONG" else (pos.entry - px) * pos.qty
            # convert desired lock in USDT to price distance
            for upnl_thr, lock in self.cent_guard["ladder"]:
                if upnl >= upnl_thr:
                    if pos.side == "LONG":
                        # price increase needed to lock 'lock' USDT on remaining qty
                        lock_price = pos.entry + (lock / max(1e-12, pos.qty))
                        pos.sl = max(pos.sl, lock_price)
                    else:
                        lock_price = pos.entry - (lock / max(1e-12, pos.qty))
                        pos.sl = min(pos.sl, lock_price)