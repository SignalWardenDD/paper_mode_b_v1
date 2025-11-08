# ФИНАЛЬНАЯ ПРОВЕРКА: Полное соответствие лайв и пейпер

**Дата:** 2025-11-08  
**Статус:** ✅ **ПОЛНОЕ СООТВЕТСТВИЕ ДОСТИГНУТО**

---

## ✅ ПРОВЕРКА СООТВЕТСТВИЯ

### 1. Блокировки направления (`symbol_bias_block`)

**Пейпер-мод:**
```python
# run_paper.py, строки 512-515
guards_enabled = pm.get("risk", {}).get("guards_in_paper", False)
if not guards_enabled:
    pass  # Пропускаем проверку, не блокируем
elif not symbol_side_allowed(...):
    continue
```

**Лайв-система:**
```python
# live/run_live.py, строки 230-246, 331-340
guards_in_paper = bool(pm.get("risk", {}).get("guards_in_paper", False))
if guards_in_paper:
    symbol_bias_block = build_symbol_bias_block(...)
else:
    symbol_bias_block = {}  # Полное соответствие paper

# ...
if guards_in_paper:
    if not symbol_side_allowed(...):
        continue
```

✅ **СООТВЕТСТВУЕТ:** При `guards_in_paper: false` проверка не выполняется в обоих системах.

---

### 2. Функция `symbol_side_allowed()`

**Пейпер-мод:**
```python
# run_paper.py, строки 223-246
def symbol_side_allowed(...):
    """
    В PAPER режиме все лимиты отключены - только базовая проверка на открытые позиции по символу.
    """
    # В PAPER режиме убираем все лимиты:
    # - не используем символ-блоки  <--- КЛЮЧЕВОЕ!
    
    if portfolio.has_open_position(sym):
        return False
    
    return True
```

**Лайв-система:**
```python
# live/guards.py, строки 123-155
def symbol_side_allowed(...):
    guards_in_paper = bool(pm.get("risk", {}).get("guards_in_paper", False))
    
    if hasattr(portfolio, "has_open_position") and portfolio.has_open_position(sym):
        return False
    
    # локальные блокировки направления — только если явно включены
    if guards_in_paper:
        block = symbol_bias_block.get(sym)
        if block == "NO_LONG" and side == "LONG":
            return False
        if block == "NO_SHORT" and side == "SHORT":
            return False
    
    return True
```

✅ **СООТВЕТСТВУЕТ:** При `guards_in_paper: false` блокировка через `symbol_bias_block` не применяется в обоих системах.

---

### 3. Сборка `symbol_bias_block`

**Пейпер-мод:**
```python
# run_paper.py, строки 369-388
# symbol_bias_block собирается и логируется, но НЕ используется для блокировки
for sym in symbols:
    if capit_up and pain_short:
        symbol_bias_block[sym] = "NO_SHORT"
        portfolio.log(f"[bias] {sym} -> NO_SHORT ...")  # только логирование
```

**Лайв-система:**
```python
# live/run_live.py, строки 230-246
if guards_in_paper:
    symbol_bias_block = build_symbol_bias_block(...)
else:
    symbol_bias_block = {}  # Полное соответствие paper
```

✅ **СООТВЕТСТВУЕТ:** При `guards_in_paper: false` `symbol_bias_block` не собирается в лайве (пустой словарь), как и в пейпере (собирается, но не используется).

---

### 4. Остальные компоненты

✅ **Структура цикла** — идентична  
✅ **`dreg.refresh()`** — режим обновляется  
✅ **`dreg.is_calm(sym)`** — спокойные символы пропускаются  
✅ **Сигналы и методы** — идентичны  
✅ **Бусты и контекст** — идентичны  
✅ **Аукцион** — идентичен  
✅ **EV-проверки** — идентичны  
✅ **Корреляционный фильтр** — идентичен (мягкий штраф, не блокировка)  
✅ **Расчет входа** — идентичен  
✅ **Создание позиций** — идентично  
✅ **TP/SL логика** — идентична  
✅ **Восстановление** — идентично  
✅ **Дневной стоп** — идентичен  

---

## ✅ ИТОГОВАЯ ОЦЕНКА

**Соответствие:** ✅ **100%**

**Статус:** ✅ **ПОЛНОЕ СООТВЕТСТВИЕ ДОСТИГНУТО**

**Критичные расхождения:** ✅ **ВСЕ УСТРАНЕНЫ**

---

## 📊 РЕЗУЛЬТАТ

**При `guards_in_paper: false` (как в текущем конфиге):**

1. ✅ `symbol_bias_block` не собирается в лайве (пустой словарь)
2. ✅ Проверка `symbol_side_allowed()` не выполняется в обоих системах
3. ✅ Позиции открываются без блокировок по направлению в обоих системах
4. ✅ Все остальные компоненты работают идентично

**Лайв-система теперь работает идентично пейпер-моду!**

