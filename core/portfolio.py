from dataclasses import dataclass, field
from typing import Dict, Optional, List, Literal
from .utils import now_utc

Side = Literal["LONG","SHORT"]

@dataclass
class Position:
    symbol: str
    side: Side
    entry: float
    sl: float
    size_usdt: float
    meta: dict = field(default_factory=dict)
    tp1_hit: bool = False
    tp2_hit: bool = False
    opened_at: object = field(default_factory=now_utc)
    qty: float = 0.0                          # notional in base = size_usdt / entry
    open_fee: float = 0.0                     # USDT
    realized_pnl_usdt: float = 0.0            # partials accumulate here
    tp1_price: Optional[float] = None         # order-like levels
    tp2_price: Optional[float] = None

class Portfolio:
    def __init__(self, costs, sizing, cooldown_bars):
        self.costs = costs
        self.sizing = sizing
        self.cooldown_bars = cooldown_bars
        self.positions: Dict[str, Position] = {}
        self.last_close_bar_idx: Dict[str, int] = {}
        self.daily_start = now_utc().date()
        self.daily_R = 0.0

        # history / logs
        self.trades: List[dict] = []          # each partial/full close
        self.logs: List[str] = []

    def log(self, msg: str):
        ts = now_utc().isoformat()
        self.logs.append(f"{ts} | {msg}")
        # cap logs
        if len(self.logs) > 2000:
            self.logs = self.logs[-1000:]

    def has_open_position(self, sym: str) -> bool:
        return sym in self.positions

    def on_open(self, sym: str, side: Side, entry: float, sl: float, ev_obj: dict, open_fee: float, qty: float):
        size = self.sizing["notional_usdt"]
        pos = Position(symbol=sym, side=side, entry=entry, sl=sl, size_usdt=size, meta=ev_obj, qty=qty, open_fee=open_fee)
        self.positions[sym] = pos
        self.log(f"OPEN {sym} {side} @ {entry:.6f} SL {sl:.6f} EV {ev_obj.get('ev', 0):.2f} fee {open_fee:.4f}")

    def _r_value(self, pos: Position, px: float) -> float:
        # R in price units = abs(entry - sl)
        r_price = abs(pos.entry - pos.sl)
        if r_price <= 0:
            return 0.0
        if pos.side == "LONG":
            return (px - pos.entry) / r_price
        else:
            return (pos.entry - px) / r_price

    def close_partial(self, sym: str, px: float, qty_fraction: float, reason: str):
        """Close fraction of position by price px; account commissions."""
        pos = self.positions.get(sym)
        if not pos or qty_fraction <= 0 or qty_fraction > 1:
            return None
        qty_close = pos.qty * qty_fraction
        # commission on close
        close_fee = (px * qty_close) * self.costs["fee_close"]
        # PnL = (direction)*(px - entry)*qty_close - fees (both sides proportionally)
        gross = (px - pos.entry) * qty_close if pos.side == "LONG" else (pos.entry - px) * qty_close
        # attribute proportional open_fee to this partial
        alloc_open_fee = pos.open_fee * qty_fraction
        pnl = gross - alloc_open_fee - close_fee
        pos.realized_pnl_usdt += pnl
        # reduce qty
        pos.qty -= qty_close
        # record trade
        R = self._r_value(pos, px)
        self.trades.append({
            "time": now_utc().isoformat(),
            "symbol": sym, "side": pos.side, "type": "PARTIAL",
            "qty_closed": qty_close, "price": px,
            "pnl_usdt": pnl, "R": R, "reason": reason
        })
        self.log(f"PARTIAL {sym} {pos.side} px={px:.6f} frac={qty_fraction:.2f} pnl={pnl:.4f} reason={reason}")
        return pnl

    def on_close(self, sym: str, exit_price: float, reason: str):
        if sym not in self.positions:
            return None
        pos = self.positions.pop(sym)
        # close remaining qty
        close_fee = (exit_price * pos.qty) * self.costs["fee_close"]
        gross = (exit_price - pos.entry) * pos.qty if pos.side == "LONG" else (pos.entry - exit_price) * pos.qty
        pnl = gross - pos.open_fee - close_fee + pos.realized_pnl_usdt  # include accumulated partial pnl
        R = self._r_value(pos, exit_price)
        self.daily_R += R
        self.trades.append({
            "time": now_utc().isoformat(),
            "symbol": sym, "side": pos.side, "type": "CLOSE",
            "qty_closed": pos.qty, "price": exit_price,
            "pnl_usdt": pnl, "R": R, "reason": reason
        })
        self.log(f"CLOSE {sym} {pos.side} @ {exit_price:.6f} pnl={pnl:.4f} R={R:.2f} reason={reason}")
        return R, pnl

    def check_daily_stop(self):
        # В PAPER режиме убираем все проверки и логирование daily_R
        # Просто обновляем дату если нужно
        if now_utc().date() != self.daily_start:
            self.daily_start = now_utc().date()
            self.daily_R = 0.0
        # Больше не логируем и не блокируем

    # -------- Stats for dashboard --------
    def stats_total(self) -> dict:
        """
        Суммирует PnL по всем событиям, включая PARTIAL_TP1/TP2, CLOSE, SL/BE.
        Ожидается, что self.trades — список словарей вида:
          {"time": ..., "symbol": "...", "side": "LONG|SHORT",
           "type": "OPEN|PARTIAL|CLOSE|SL|BE",
           "pnl_usdt": float, ...}
        """
        if not self.trades:
            return {"trades": 0, "wins": 0, "losses": 0, "pnl_usdt": 0.0, "pf": 0.0, "winrate": 0.0}
        
        # Берём все события с фиксацией PnL (PARTIAL и CLOSE)
        pnl_list = [t["pnl_usdt"] for t in self.trades if t.get("type") in ("PARTIAL", "CLOSE", "SL", "TP1", "TP2")]
        if not pnl_list:
            return {"trades": 0, "wins": 0, "losses": 0, "pnl_usdt": 0.0, "pf": 0.0, "winrate": 0.0}
        
        wins = sum(1 for x in pnl_list if x > 0)
        losses = sum(1 for x in pnl_list if x <= 0)
        gross_pos = sum(x for x in pnl_list if x > 0) or 0.0
        gross_neg = -sum(x for x in pnl_list if x < 0) or 0.0
        pf = (gross_pos / gross_neg) if gross_neg > 0 else (gross_pos > 0 and 999.0 or 0.0)
        winrate = (wins / max(1, wins + losses)) * 100.0
        return {
            "trades": len(pnl_list),
            "wins": wins, "losses": losses,
            "pnl_usdt": sum(pnl_list),
            "pf": pf, "winrate": winrate
        }

    def stats_by_direction(self) -> dict:
        by = {"LONG": [], "SHORT": []}
        for t in self.trades:
            if t.get("type") not in ("PARTIAL", "CLOSE", "SL", "TP1", "TP2"):
                continue
            by[t["side"]].append(t["pnl_usdt"])
        out = {}
        for side, lst in by.items():
            if not lst:
                out[side] = {"trades":0, "pnl_usdt":0.0, "pf":0.0}
            else:
                gross_pos = sum(x for x in lst if x > 0)
                gross_neg = -sum(x for x in lst if x < 0)
                pf = (gross_pos / gross_neg) if gross_neg > 0 else (gross_pos > 0 and 999.0 or 0.0)
                out[side] = {"trades": len(lst), "pnl_usdt": sum(lst), "pf": pf}
        return out

    def stats_by_symbol(self) -> dict:
        agg = {}
        for t in self.trades:
            if t.get("type") not in ("PARTIAL", "CLOSE", "SL", "TP1", "TP2"):
                continue
            agg.setdefault(t["symbol"], []).append(t["pnl_usdt"])
        out = {}
        for sym, lst in agg.items():
            gross_pos = sum(x for x in lst if x > 0)
            gross_neg = -sum(x for x in lst if x < 0)
            pf = (gross_pos / gross_neg) if gross_neg > 0 else (gross_pos > 0 and 999.0 or 0.0)
            out[sym] = {"trades": len(lst), "pnl_usdt": sum(lst), "pf": pf}
        return out

    # Dashboard helpers
    def all_positions(self):
        return list(self.positions.values())

    def trade_history(self, limit: int = 200) -> List[dict]:
        return self.trades[-limit:]

    def get_logs(self, limit: int = 200) -> List[str]:
        return self.logs[-limit:]