# КРИТИЧЕСКОЕ РАСХОЖДЕНИЕ: Блокировки направления

**Дата:** 2025-11-08  
**Проблема:** Лайв-система блокирует направления через `symbol_bias_block`, а пейпер-мод НЕ блокирует.

---

## 🔴 КРИТИЧЕСКАЯ ПРОБЛЕМА

### В пейпер-моде:

1. **`symbol_side_allowed()` НЕ используется для блокировки:**
```python
# строка 512-515 в run_paper.py
guards_enabled = pm.get("risk", {}).get("guards_in_paper", False)
if not guards_enabled:
    # В paper режиме не блокируем, только логируем (если есть причина)
    pass  # Пропускаем проверку, не блокируем
elif not symbol_side_allowed(...):
    continue
```

**В конфиге:** `guards_in_paper: false` → проверка НЕ выполняется!

2. **`symbol_side_allowed()` НЕ использует `symbol_bias_block`:**
```python
# строка 223-246 в run_paper.py
def symbol_side_allowed(...):
    """
    В PAPER режиме все лимиты отключены - только базовая проверка на открытые позиции по символу.
    """
    # В PAPER режиме убираем все лимиты:
    # - не ограничиваем количество позиций одного направления
    # - не блокируем по daily_R
    # - не блокируем по тренд-флагу
    # - не используем символ-блоки  <--- КЛЮЧЕВОЕ!
    
    # Единственная проверка: не открываем вторую позицию по тому же символу
    if portfolio.has_open_position(sym):
        return False
    
    return True
```

3. **`symbol_bias_block` собирается, но НЕ используется:**
```python
# строка 369-388 в run_paper.py
# symbol_bias_block собирается и логируется, но НЕ используется для блокировки
for sym in symbols:
    if capit_up and pain_short:
        symbol_bias_block[sym] = "NO_SHORT"
        portfolio.log(f"[bias] {sym} -> NO_SHORT ...")  # только логирование
```

---

### В лайв-системе (ТЕКУЩАЯ РЕАЛИЗАЦИЯ):

1. **`symbol_side_allowed()` ВСЕГДА вызывается:**
```python
# строка 319-327 в live/run_live.py
# === Разрешение направления (symbol-level) — как в пейпере ===
side = best["side"]
try:
    if not symbol_side_allowed(sym, side, dreg, portfolio, symbol_bias_block, best, pm):
        portfolio.log(f"{sym}: side '{side}' not allowed by bias/position guard → skip")
        continue  # БЛОКИРУЕТ!
```

2. **`symbol_side_allowed()` в `live/guards.py` использует `symbol_bias_block`:**
```python
# строка 123-151 в live/guards.py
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
- В пейпер-моде позиции открываются даже при наличии `symbol_bias_block`
- В лайв-системе позиции блокируются, если есть `symbol_bias_block`

**Это НЕ соответствует текущей работе пейпер-мода!**

---

## ✅ РЕШЕНИЕ

Нужно исправить лайв-систему, чтобы она работала точно так же, как пейпер-мод:

1. **Убрать проверку `symbol_side_allowed()` из лайв-системы** (или сделать её условной, как в пейпере)
2. **Исправить `symbol_side_allowed()` в `live/guards.py`**, чтобы он работал как в пейпере:
   - Только проверял `has_open_position(sym)`
   - НЕ использовал `symbol_bias_block` для блокировки
   - Возвращал `True` во всех остальных случаях

---

## 📊 ВЛИЯНИЕ

**Критичность:** 🔴 **КРИТИЧНО**

Лайв-система будет блокировать позиции, которые пейпер-мод открывает. Это приведет к расхождению в поведении и результатах.

