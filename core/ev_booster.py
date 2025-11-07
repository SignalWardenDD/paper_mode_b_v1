"""
Буст и штраф EV сигналов на основе рыночного контекста.
Не блокирует сделки, а меняет их приоритет.
"""


def boost_ev(raw_signal, mc_1h, sweep_ctx, bar_ctx):
    """
    Усиливает или штрафует EV сигнала на основе контекста.
    
    Args:
        raw_signal: dict с полями {"side", "score" (ev), "name", ...}
        mc_1h: dict с полем "bias_1h": "LONG"/"SHORT"/"NEUTRAL"
        sweep_ctx: результат detect_liquidity_sweep (имеет поле sweep: "DOWN_GRAB"/"UP_GRAB"/None)
        bar_ctx: результат bar_control (имеет поля control: "BULL"/"BEAR"/"NONE", strength)
    
    Returns:
        dict с обновлённым score (ev) и reason
    """
    if not raw_signal:
        return raw_signal
    
    boosted = raw_signal.copy()
    side = raw_signal.get("side", "").upper()
    # Используем "score" из сигнала (это EV в нашей системе)
    ev_new = raw_signal.get("score", 0.0)
    reason_new = raw_signal.get("name", "unknown")
    
    # 1. Буст от 1h структуры
    bias_1h = mc_1h.get("bias_1h", "NEUTRAL")
    if bias_1h == "LONG" and side == "LONG":
        ev_new += 0.06
        reason_new += "|1hLONG"
    elif bias_1h == "SHORT" and side == "SHORT":
        ev_new += 0.06
        reason_new += "|1hSHORT"
    
    # 2. Буст от ликвидности (усилен и симметричен)
    sweep = sweep_ctx.sweep if sweep_ctx and hasattr(sweep_ctx, 'sweep') else None
    if sweep == "DOWN_GRAB":
        # Бычий захват: контр-шорт режем, лонг бустим
        if side == "LONG":
            ev_new += 0.10
            reason_new += "|LQ_DN"
        else:  # SHORT
            ev_new -= 0.10
            reason_new += "|LQ_DN"
    elif sweep == "UP_GRAB":
        # Медвежий захват: контр-лонг режем, шорт бустим
        if side == "SHORT":
            ev_new += 0.10
            reason_new += "|LQ_UP"
        else:  # LONG
            ev_new -= 0.10
            reason_new += "|LQ_UP"
    
    # 3. BAR (микро-свеча 15m): жёсткий штраф за контр-входы
    control = bar_ctx.control if bar_ctx and hasattr(bar_ctx, 'control') else "NONE"
    strength = bar_ctx.strength if bar_ctx and hasattr(bar_ctx, 'strength') else 0.0
    
    # Используем strength для более точной оценки (0..1)
    if control == "BULL":
        bar_score = strength  # +1 для бычьего контроля
    elif control == "BEAR":
        bar_score = -strength  # -1 для медвежьего контроля
    else:
        bar_score = 0.0
    
    # Симметричный бонус/штраф от контроля бара
    if side == "LONG":
        ev_new += 0.06 * bar_score  # бонус если BULL, штраф если BEAR
    else:  # SHORT
        ev_new -= 0.06 * bar_score  # бонус если BEAR, штраф если BULL
    
    if control == "BULL" and side == "LONG":
        reason_new += "|BULLBAR"
    elif control == "BEAR" and side == "SHORT":
        reason_new += "|BEARBAR"
    
    # Жёсткий штраф за контр-входы против BAR
    if control == "BULL" and side == "SHORT":
        ev_new -= 0.10
        reason_new += "|BAR_CONTRA"
    elif control == "BEAR" and side == "LONG":
        ev_new -= 0.10
        reason_new += "|BAR_CONTRA"
    
    boosted["score"] = max(0.0, ev_new)  # EV не может быть отрицательным
    boosted["name"] = reason_new
    boosted["boosted_ev"] = ev_new  # сохраняем для логов
    
    return boosted

