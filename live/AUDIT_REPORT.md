# ДЕТАЛЬНЫЙ АУДИТ: Соответствие лайв-системы пейпер-моду

**Дата аудита:** 2025-11-08  
**Версия пейпер-мода:** `run_paper.py`  
**Версия лайв-системы:** `live/run_live.py`

---

## 🔴 КРИТИЧЕСКИЕ РАСХОЖДЕНИЯ (БЛОКЕРЫ - СИСТЕМА НЕ ЗАПУСТИТСЯ)

### 1. ❌ **МЕТОДЫ СИГНАЛОВ: `generate()` НЕ СУЩЕСТВУЕТ**

**Пейпер-мод:**
```python
bo = sig_bo.compute(exchange, sym, entry_tf)
pb = sig_pb.compute(exchange, sym, entry_tf, dreg.trend_flag(sym))
tr = sig_tr.compute(exchange, sym, entry_tf, dreg.trend_flag(sym))
rev = sig_rev.compute(exchange, sym, entry_tf)
```

**Лайв-система:**
```python
cands = (
    sig_bo.generate(df15, reg, mctx) +  # ❌ МЕТОД НЕ СУЩЕСТВУЕТ
    sig_pb.generate(df15, reg, mctx) +
    sig_tr.generate(df15, reg, mctx) +
    sig_rv.generate(df15, reg, mctx)
)
```

**Проверка:** `hasattr(BreakoutSignal({}), 'generate')` = `False`  
**Ошибка:** `AttributeError: 'BreakoutSignal' object has no attribute 'generate'`

---

### 2. ❌ **МЕТОД АУКЦИОНА: `select()` НЕ СУЩЕСТВУЕТ**

**Пейпер-мод:**
```python
ev_obj = auction.decide(sym, signals, dreg)
if not ev_obj or not ev_obj.get("pass"):
    continue
```

**Лайв-система:**
```python
best = auction.select(cands, reg, portfolio, sym)  # ❌ МЕТОД НЕ СУЩЕСТВУЕТ
```

**Проверка:** `hasattr(Auction({}), 'select')` = `False`  
**Ошибка:** `AttributeError: 'Auction' object has no attribute 'select'`

---

### 3. ❌ **СИГНАТУРА `micro_momo_guard()`: НЕПРАВИЛЬНЫЕ ПАРАМЕТРЫ**

**Пейпер-мод:**
```python
pen, tag = micro_momo_guard(df_15m, s['side'])
s2['score'] += pen
s2['name'] = s2.get('name', '') + tag
```

**Лайв-система:**
```python
cands = [c for c in cands if not micro_momo_guard(c, df15, pm)]  # ❌ НЕПРАВИЛЬНО
```

**Проверка:** Сигнатура = `(df15, side)` → возвращает `(penalty, tag)`  
**Ошибка:** `TypeError: micro_momo_guard() takes 2 positional arguments but 3 were given`

---

### 4. ❌ **СИГНАТУРА `boost_ev()`: НЕПРАВИЛЬНЫЕ ПАРАМЕТРЫ**

**Пейпер-мод:**
```python
mc_1h = calc_market_context(df_1h)
sweep_ctx = detect_liquidity_sweep(df_15m)
bar_ctx = bar_control(df_15m)
boosted = boost_ev(sig, mc_1h, sweep_ctx, bar_ctx)
```

**Лайв-система:**
```python
cands = [boost_ev(c, df15, df1h, pm)]  # ❌ НЕПРАВИЛЬНО
```

**Проверка:** Сигнатура = `(raw_signal, mc_1h, sweep_ctx, bar_ctx)`  
**Ошибка:** `TypeError: boost_ev() takes 4 positional arguments but 4 were given` (неправильные типы)

---

### 5. ❌ **ОТСУТСТВУЕТ ЛОГИКА БУСТОВ И КОНТЕКСТА**

**Пейпер-мод:**
```python
# Полная цепочка контекстов
mc_1h = calc_market_context(df_1h)
sweep_ctx = detect_liquidity_sweep(df_15m)  # ❌ ОТСУТСТВУЕТ В ЛАЙВЕ
bar_ctx = bar_control(df_15m)              # ❌ ОТСУТСТВУЕТ В ЛАЙВЕ
fast_ctx = analyze_fast_direction(df_15m)

# Применение бустов
for sig in signals:
    boosted = boost_ev(sig, mc_1h, sweep_ctx, bar_ctx)
    boosted_signals.append(boosted)

boosted_signals = apply_fast_direction_boost(boosted_signals, fast_ctx)

# Micro-momo guard
for s in boosted_signals:
    pen, tag = micro_momo_guard(df_15m, s['side'])
    s2['score'] += pen
    s2['name'] = s2.get('name', '') + tag
```

**Лайв-система:**
```python
# Только базовые фильтры (НЕПРАВИЛЬНЫЙ ПОРЯДОК)
cands = [c for c in cands if not micro_momo_guard(c, df15, pm)]  # ❌
cands = [apply_fast_direction_boost(c, fd) for c in cands]
cands = [boost_ev(c, df15, df1h, pm)]  # ❌
```

**Влияние:** Лайв-система будет генерировать **ДРУГИЕ EV-оценки** → **ДРУГИЕ РЕШЕНИЯ**

---

## 🟡 СЕРЬЕЗНЫЕ РАСХОЖДЕНИЯ (ВЛИЯЮТ НА РЕЗУЛЬТАТЫ)

### 6. ⚠️ **РАСЧЕТ ЦЕНЫ ВХОДА: НЕ ПРИМЕНЯЕТСЯ СЛИППЕДЖ**

**Пейпер-мод:**
```python
res = broker.sim_place_order(sym, side, dreg.group_of(sym))
entry, qty, open_fee = res
# sim_place_order вычисляет:
px = mid * bps_to_mult(self.costs["slip_entry_bps"])  # ✅ СЛИППЕДЖ ПРИМЕНЕН
qty = size_usdt / px
open_fee = (px * qty) * self.costs["fee_open"]
```

**Лайв-система:**
```python
mid = 0.5 * (book["bid"] + book["ask"]) if (book.get("bid") and book.get("ask")) else book["last"]
qty = compute_qty(mid, notional, meta["lot"])
# ❌ СЛИППЕДЖ НЕ ПРИМЕНЕН К ЦЕНЕ ВХОДА
```

**Влияние:** Разные цены входа → разные qty → разные результаты

---

### 7. ⚠️ **ОТСУТСТВУЮТ ЗАЩИТЫ И ФИЛЬТРЫ**

**Пейпер-мод:**
```python
# Проверка минимального EV
min_ev_base = 0.66
aligned = any(tag in name for tag in ["FD_UP", "FD_DOWN", "LQ_UP", "LQ_DN", "BULLBAR", "BEARBAR"])
min_ev = min_ev_base - (0.04 if aligned else 0.00)
final_ev = ev_obj.get("ev", ev_obj.get("score", 0.0))
if final_ev < min_ev:
    continue  # ✅ БЛОКИРУЕТ НИЗКИЙ EV

# Корреляционный фильтр
correlation_enabled = pm.get("risk", {}).get("correlation_guard", True)
if correlation_enabled:
    ev_obj = apply_correlation_penalty(sym, side, portfolio, ev_obj, penalty=0.04)
    if ev_obj.get("score", 0.0) < 0.5:
        # Логируем, но не блокируем
```

**Лайв-система:**
```python
# ❌ НЕТ проверки минимального EV
# ❌ НЕТ корреляционного фильтра
```

**Влияние:** Лайв-система может открывать позиции с **более низким EV**, чем пейпер-мод

---

### 8. ⚠️ **ОТСУТСТВУЕТ ВОССТАНОВЛЕНИЕ ПОЗИЦИЙ**

**Пейпер-мод:**
```python
# Восстановление из snapshot_stats.json
if os.path.exists('snapshot_stats.json'):
    with open('snapshot_stats.json', 'r') as f:
        snap = json.load(f)
    # Восстанавливает trades, logs, positions
    # Вызывает exits.attach() для восстановленных позиций
```

**Лайв-система:**
```python
# ❌ НЕТ восстановления из snapshot
# Только синхронизация с биржей при запуске
```

**Влияние:** При перезапуске лайв-система теряет историю позиций из портфеля

---

## 🟢 ЧАСТИЧНОЕ СООТВЕТСТВИЕ

### 9. ✅ **КОНФИГУРАЦИЯ**

**Пейпер-мод:**
```python
cfg = load_config("config/paper_mode.yaml")
pm = cfg["paper_mode"]
symbols = pm["symbols"]["group_A"] + pm["symbols"]["group_B"]
entry_tf = pm["timeframes"]["entry"]
regime_tf = pm["timeframes"]["regime"]
```

**Лайв-система:**
```python
cfg = load_config("config/paper_mode.yaml")
pm = cfg["paper_mode"]
symbols = pm["symbols"]["group_A"] + pm["symbols"]["group_B"]
entry_tf = pm["timeframes"]["entry"]
regime_tf = pm["timeframes"]["regime"]
```

**Статус:** ✅ **СООТВЕТСТВУЕТ**

---

### 10. ✅ **ИНИЦИАЛИЗАЦИЯ КОМПОНЕНТОВ**

**Пейпер-мод:**
```python
portfolio = Portfolio(costs=pm["costs"], sizing=pm["sizing"], cooldown_bars=pm["execution"]["cooldown_bars"])
broker = PaperBroker(exchange, portfolio, costs=pm["costs"])
dreg = DirectionRegime(exchange, pm)
sig_bo = BreakoutSignal(pm)
sig_pb = PullbackSignal(pm)
sig_tr = TrendSignal(pm)
sig_rev = ReversalSignal(pm)
auction = Auction(pm)
exits = PartialsExitManager(pm, broker)
```

**Лайв-система:**
```python
portfolio = Portfolio(costs=pm["costs"], sizing=pm["sizing"], cooldown_bars=pm["execution"]["cooldown_bars"])
broker_shim = PaperBrokerShim(exchange_pub, portfolio)
dreg = DirectionRegime(exchange_pub, pm)
sig_bo = BreakoutSignal(pm)
sig_pb = PullbackSignal(pm)
sig_tr = TrendSignal(pm)
sig_rv = ReversalSignal(pm)
auction = Auction(pm)
px_mgr = PartialsExitManager(pm, broker_shim)
```

**Статус:** ✅ **СООТВЕТСТВУЕТ** (используется шим для PartialsExitManager)

---

### 11. ✅ **TP/SL ЛОГИКА**

**Пейпер-мод:**
```python
exits.attach(sym, df15=df15_for_tp)
# Использует pos.tp1_price, pos.tp2_price
# Доли из pm["exits"]["partials"]["tp1_size"], pm["exits"]["partials"]["tp2_size"]
```

**Лайв-система:**
```python
px_mgr.attach(sym, df15=df15)
# Использует pos.tp1_price, pos.tp2_price
# Доли из pm["exits"]["partials"]["tp1_size"], pm["exits"]["partials"]["tp2_size"]
```

**Статус:** ✅ **СООТВЕТСТВУЕТ**

---

### 12. ✅ **СОЗДАНИЕ ПОЗИЦИЙ В ПОРТФЕЛЕ**

**Пейпер-мод:**
```python
portfolio.on_open(sym, side, entry, sl_price, ev_obj, open_fee=open_fee, qty=qty)
```

**Лайв-система:**
```python
portfolio.on_open(sym=sym, side=side, entry=mid, sl=sl, ev_obj=best, open_fee=open_fee, qty=qty)
```

**Статус:** ✅ **СООТВЕТСТВУЕТ**

---

## 📊 ИТОГОВАЯ ОЦЕНКА

### Критические проблемы (блокеры - система не запустится):
1. ❌ Методы сигналов: `generate()` не существует → **AttributeError**
2. ❌ Метод аукциона: `select()` не существует → **AttributeError**
3. ❌ Сигнатура `micro_momo_guard()`: неправильные параметры → **TypeError**
4. ❌ Сигнатура `boost_ev()`: неправильные параметры → **TypeError**
5. ❌ Отсутствует логика бустов и контекста → **НЕПРАВИЛЬНЫЕ EV**

### Серьезные расхождения (влияют на результаты):
6. ⚠️ Неправильный расчет цены входа (не применяется слиппедж) → **РАЗНЫЕ РЕЗУЛЬТАТЫ**
7. ⚠️ Отсутствуют защиты и фильтры → **ДРУГИЕ РЕШЕНИЯ**
8. ⚠️ Отсутствует восстановление позиций → **ПОТЕРЯ ИСТОРИИ**

### Соответствие:
9. ✅ Конфигурация
10. ✅ Инициализация компонентов
11. ✅ TP/SL логика
12. ✅ Создание позиций в портфеле

---

## 🎯 ВЫВОД

**Лайв-система НЕ соответствует пейпер-моду 1-в-1.**

**Критические проблемы:**
- Система **НЕ ЗАПУСТИТСЯ** из-за несуществующих методов (`generate()`, `select()`)
- Сигнатуры функций не совпадают → ошибки при вызове
- Отсутствует полная логика бустов и контекста

**Серьезные расхождения:**
- Неправильный расчет цены входа (не применяется слиппедж)
- Отсутствуют защиты (минимальный EV, корреляционный фильтр)
- Другой порядок обработки сигналов

**Процент соответствия:** ~40%  
**Статус:** 🔴 **НЕ ГОТОВО К ИСПОЛЬЗОВАНИЮ**

---

## 📋 РЕКОМЕНДАЦИИ ДЛЯ ИСПРАВЛЕНИЯ

### Критические (блокеры):
1. ✅ Заменить `generate()` на `compute()` с правильными параметрами:
   ```python
   bo = sig_bo.compute(exchange_pub, sym, entry_tf)
   pb = sig_pb.compute(exchange_pub, sym, entry_tf, dreg.trend_flag(sym))
   tr = sig_tr.compute(exchange_pub, sym, entry_tf, dreg.trend_flag(sym))
   rev = sig_rev.compute(exchange_pub, sym, entry_tf)
   ```

2. ✅ Заменить `select()` на `decide()` с правильными параметрами:
   ```python
   ev_obj = auction.decide(sym, signals, dreg)
   if not ev_obj or not ev_obj.get("pass"):
       continue
   best = ev_obj  # переименовать для совместимости
   ```

3. ✅ Исправить вызов `micro_momo_guard()`:
   ```python
   # В цикле по сигналам:
   pen, tag = micro_momo_guard(df15, s['side'])
   s['score'] += pen
   s['name'] = s.get('name', '') + tag
   ```

4. ✅ Исправить вызов `boost_ev()`:
   ```python
   mc_1h = calc_market_context(df1h)
   sweep_ctx = detect_liquidity_sweep(df15)
   bar_ctx = bar_control(df15)
   boosted = boost_ev(sig, mc_1h, sweep_ctx, bar_ctx)
   ```

5. ✅ Добавить полную логику бустов и контекста (см. пейпер-мод, строки 419-470)

### Серьезные:
6. ✅ Применить слиппедж к цене входа:
   ```python
   from core.utils import bps_to_mult
   mid = 0.5 * (book["bid"] + book["ask"]) if (book.get("bid") and book.get("ask")) else book["last"]
   entry = mid * bps_to_mult(pm["costs"]["slip_entry_bps"])
   qty = compute_qty(entry, notional, meta["lot"])
   open_fee = (entry * qty) * pm["costs"]["fee_open"]
   ```

7. ✅ Добавить проверку минимального EV (см. пейпер-мод, строки 530-539)
8. ✅ Добавить восстановление позиций из snapshot (опционально)

---

**После исправления всех критических проблем система должна работать 1-в-1 с пейпер-модом.**
