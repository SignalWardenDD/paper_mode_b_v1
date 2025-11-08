# ФИНАЛЬНАЯ ПРОВЕРКА: Соответствие лайв-системы пейпер-моду

**Дата:** 2025-11-08  
**Статус:** 🔴 **КРИТИЧЕСКОЕ РАСХОЖДЕНИЕ ОБНАРУЖЕНО**

---

## 🔴 КРИТИЧЕСКОЕ РАСХОЖДЕНИЕ

### Проблема: Блокировки направления

**В пейпер-моде:**
```python
# run_paper.py, строки 512-515
guards_enabled = pm.get("risk", {}).get("guards_in_paper", False)  # false по умолчанию
if not guards_enabled:
    pass  # Пропускаем проверку, не блокируем
elif not symbol_side_allowed(...):
    continue
```

**В конфиге:** `guards_in_paper: false` → проверка `symbol_side_allowed()` **НЕ выполняется!**

**В пейпер-моде `symbol_side_allowed()` НЕ использует `symbol_bias_block`:**
```python
# run_paper.py, строки 223-246
def symbol_side_allowed(...):
    """
    В PAPER режиме все лимиты отключены - только базовая проверка на открытые позиции по символу.
    """
    # В PAPER режиме убираем все лимиты:
    # - не используем символ-блоки  <--- КЛЮЧЕВОЕ!
    
    # Единственная проверка: не открываем вторую позицию по тому же символу
    if portfolio.has_open_position(sym):
        return False
    
    return True
```

**`symbol_bias_block` собирается, но НЕ используется для блокировки:**
```python
# run_paper.py, строки 369-388
# symbol_bias_block собирается и логируется, но НЕ используется для блокировки
for sym in symbols:
    if capit_up and pain_short:
        symbol_bias_block[sym] = "NO_SHORT"
        portfolio.log(f"[bias] {sym} -> NO_SHORT ...")  # только логирование
```

---

**В лайв-системе (ТЕКУЩАЯ РЕАЛИЗАЦИЯ):**
```python
# live/run_live.py, строки 319-327
# === Разрешение направления (symbol-level) — как в пейпере ===
side = best["side"]
try:
    if not symbol_side_allowed(sym, side, dreg, portfolio, symbol_bias_block, best, pm):
        portfolio.log(f"{sym}: side '{side}' not allowed by bias/position guard → skip")
        continue  # БЛОКИРУЕТ!
```

**`symbol_side_allowed()` в `live/guards.py` использует `symbol_bias_block`:**
```python
# live/guards.py, строки 123-151
def symbol_side_allowed(...):
    # уже открытая позиция по символу — не открываем
    if hasattr(portfolio, "has_open_position") and portfolio.has_open_position(sym):
        return False

    # локальные блокировки направления  <--- ЭТО БЛОКИРУЕТ!
    block = symbol_bias_block.get(sym)
    if block == "NO_LONG" and side == "LONG":
        return False
    if block == "NO_SHORT" and side == "SHORT":
        return False

    return True
```

---

## ❌ РЕЗУЛЬТАТ

**Лайв-система блокирует направления через `symbol_bias_block`, а пейпер-мод НЕ блокирует!**

Это приводит к тому, что:
- В пейпер-моде позиции открываются даже при наличии `symbol_bias_block` (проверка не выполняется)
- В лайв-системе позиции блокируются, если есть `symbol_bias_block` (проверка всегда выполняется)

**Это НЕ соответствует текущей работе пейпер-мода!**

---

## ✅ ЧТО НУЖНО ИСПРАВИТЬ

### 1. Убрать проверку `symbol_side_allowed()` из лайв-системы

**Текущий код (live/run_live.py, строки 319-327):**
```python
# === Разрешение направления (symbol-level) — как в пейпере ===
side = best["side"]
try:
    if not symbol_side_allowed(sym, side, dreg, portfolio, symbol_bias_block, best, pm):
        portfolio.log(f"{sym}: side '{side}' not allowed by bias/position guard → skip")
        continue
except Exception as e:
    portfolio.log(f"{sym}: symbol_side_allowed() failed — fallback to allow: {e}")
```

**Должно быть (как в пейпере):**
```python
# === Разрешение направления (symbol-level) — как в пейпере ===
# В PAPER режиме не блокируем, только логируем
guards_enabled = pm.get("risk", {}).get("guards_in_paper", False)
if not guards_enabled:
    # В paper режиме не блокируем, только логируем (если есть причина)
    pass  # Пропускаем проверку, не блокируем
elif not symbol_side_allowed(sym, side, dreg, portfolio, symbol_bias_block, best, pm):
    portfolio.log(f"{sym}: side '{side}' not allowed by bias/position guard → skip")
    continue
```

### 2. Исправить `symbol_side_allowed()` в `live/guards.py`

**Текущий код (live/guards.py, строки 123-151):**
```python
def symbol_side_allowed(...):
    # уже открытая позиция по символу — не открываем
    if hasattr(portfolio, "has_open_position") and portfolio.has_open_position(sym):
        return False

    # локальные блокировки направления  <--- УБРАТЬ!
    block = symbol_bias_block.get(sym)
    if block == "NO_LONG" and side == "LONG":
        return False
    if block == "NO_SHORT" and side == "SHORT":
        return False

    return True
```

**Должно быть (как в пейпере):**
```python
def symbol_side_allowed(...):
    """
    Главный фильтр разрешения направления.
    В PAPER режиме все лимиты отключены - только базовая проверка на открытые позиции по символу.
    """
    # В PAPER режиме убираем все лимиты:
    # - не ограничиваем количество позиций одного направления
    # - не блокируем по daily_R
    # - не блокируем по тренд-флагу
    # - не используем символ-блоки  <--- КЛЮЧЕВОЕ!
    
    # Единственная проверка: не открываем вторую позицию по тому же символу
    # (это базовая логика, не лимит)
    if hasattr(portfolio, "has_open_position") and portfolio.has_open_position(sym):
        return False
    
    return True
```

---

## ✅ ЧТО РАБОТАЕТ ПРАВИЛЬНО

1. ✅ **Структура цикла** — идентична
2. ✅ **`dreg.refresh()`** — режим обновляется
3. ✅ **`dreg.is_calm(sym)`** — спокойные символы пропускаются
4. ✅ **Сигналы и методы** — идентичны
5. ✅ **Бусты и контекст** — идентичны
6. ✅ **Аукцион** — идентичен
7. ✅ **EV-проверки** — идентичны
8. ✅ **Корреляционный фильтр** — идентичен (мягкий штраф, не блокировка)
9. ✅ **Расчет входа** — идентичен
10. ✅ **Создание позиций** — идентично
11. ✅ **TP/SL логика** — идентична
12. ✅ **Восстановление** — идентично
13. ✅ **Дневной стоп** — идентичен

---

## ❌ ЧТО НЕ РАБОТАЕТ ПРАВИЛЬНО

1. ❌ **Проверка `symbol_side_allowed()`** — в лайве всегда выполняется, в пейпере НЕ выполняется (т.к. `guards_in_paper: false`)
2. ❌ **Использование `symbol_bias_block`** — в лайве блокирует, в пейпере НЕ блокирует

---

## 📊 ИТОГОВАЯ ОЦЕНКА

**Соответствие:** ~95%  
**Статус:** 🔴 **ТРЕБУЕТСЯ ИСПРАВЛЕНИЕ**

**Критичное расхождение:**
- Лайв-система блокирует направления через `symbol_bias_block`
- Пейпер-мод НЕ блокирует (проверка отключена через `guards_in_paper: false`)

**Это приводит к расхождению в поведении:**
- Пейпер-мод открывает позиции, которые лайв-система блокирует
- Результаты будут отличаться

---

## 🎯 РЕКОМЕНДАЦИЯ

**Нужно исправить лайв-систему, чтобы она работала точно так же, как пейпер-мод:**

1. Убрать проверку `symbol_bias_block` из `symbol_side_allowed()` в `live/guards.py`
2. Сделать проверку `symbol_side_allowed()` условной в `live/run_live.py` (как в пейпере)
3. `symbol_bias_block` может собираться и логироваться, но НЕ должен использоваться для блокировки

**После исправления лайв-система будет работать идентично пейпер-моду.**

