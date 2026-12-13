"""
test_accuracy.py — проверка точности учёта простоя на смоделированных данных.
Имитируем ввод с клавиатуры и мыши, сборщик опрашивается раз в секунду.
Правило: пауза между двумя вводами — работа, если она не больше порога, и простой, если больше.
Запуск: py tests\\test_accuracy.py
"""

import bisect                                               # поиск последнего ввода по времени
import pathlib                                              # работа с путями
import random                                               # случайные паузы
import sys                                                  # путь поиска модулей
import tempfile                                             # временная база
from datetime import datetime                               # точный момент начала

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались storage и collector

import storage                                              # база
import collector                                            # сборщик

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "accuracy.db"  # тестовая база, рабочая не трогается
random.seed(7)                                              # одинаковый результат при каждом запуске

LIMIT = 120                                                 # порог простоя, секунд
T0 = datetime(2026, 12, 12, 9, 0, 0).timestamp()            # начало смоделированного дня
DURATION = 3 * 3600                                         # длительность, секунд
END = T0 + DURATION                                         # конец смоделированного периода

# Моменты ввода: сначала точные паузы у порога (119, 120, 121 с), потом случайные.
inputs = [T0]                                               # первый ввод в начале
for gap in (119, 120, 121):                                 # точные паузы у порога
    inputs.append(inputs[-1] + gap)                         # добавляем ввод через паузу
t = inputs[-1]                                              # текущий момент последнего ввода
while t < END:                                              # случайные вводы до конца периода
    r = random.random()                                     # случайное число от 0 до 1
    if r < 0.7:    gap = random.randint(1, 60)              # обычные паузы
    elif r < 0.9:  gap = random.randint(61, 300)            # средние паузы
    else:          gap = random.randint(301, 1500)          # длинные перерывы
    t += gap                                                # момент следующего ввода
    inputs.append(t)                                        # запоминаем

state = {"now": T0}                                         # текущий момент для подмены ввода

def last_input(ts):
    """Момент последнего ввода не позже ts."""
    i = bisect.bisect_right(inputs, ts) - 1                 # индекс последнего ввода не позже ts
    return inputs[i] if i >= 0 else T0                      # если ввода не было, считаем началом

collector.idle_seconds = lambda: state["now"] - last_input(state["now"])  # подменяем чтение ввода
collector.foreground_app = lambda: "chrome.exe"             # подменяем активную программу

c = collector.Collector()                                   # создаём сборщик
c.con = storage.connect()                                   # подключаемся к тестовой базе
c.floor = T0                                                # до T0 всё записано
c.last_tick = T0                                            # первый опрос в T0
c.last_flush = T0                                           # последнее сохранение в T0
c.idle_limit = LIMIT                                        # порог простоя

for sec in range(1, DURATION + 1):                          # опрос раз в секунду, как в программе
    state["now"] = T0 + sec                                 # текущий момент
    c.tick(T0 + sec)                                        # один шаг сборщика
c.stop(END)                                                 # закрываем открытый отрезок

rows = storage.segments_between(c.con, T0, END)             # все записанные отрезки

def expected_work():
    """Сколько секунд работы должно быть по правилу: паузы не больше порога."""
    total = 0.0                                             # накопитель
    for i, start in enumerate(inputs):                      # каждый ввод задаёт начало промежутка
        if start >= END:                                    # за концом периода не считаем
            break
        nxt = inputs[i + 1] if i + 1 < len(inputs) else END  # конец промежутка: следующий ввод или конец периода
        nxt = min(nxt, END)                                 # не дальше конца периода
        length = nxt - start                                # длина промежутка
        if length <= LIMIT:                                 # пауза не больше порога — работа; больше — простой
            total += length
    return total

def state_at(ts):
    """Состояние, записанное в базе в момент ts."""
    for s, e, st, _app in rows:                             # перебираем отрезки
        if s <= ts < e:                                     # момент попал в отрезок
            return st
    return None                                             # в этот момент ничего не записано

work_actual = sum(min(e, END) - max(s, T0) for s, e, st, _ in rows if st == storage.WORK)   # работа в базе
idle_actual = sum(min(e, END) - max(s, T0) for s, e, st, _ in rows if st == storage.IDLE)   # простой в базе
exp = expected_work()                                       # ожидаемая работа

print(f"Ожидаемая работа: {exp:.0f} с, записано: {work_actual:.0f} с")
print(f"Простой в базе: {idle_actual:.0f} с, всего: {work_actual + idle_actual:.0f} из {DURATION} с")

# Точечные проверки на границе порога.
assert state_at(T0 + 100) == storage.WORK, "пауза 119 с: должна быть работа"
assert state_at(T0 + 200) == storage.WORK, "пауза 120 с: ещё не больше порога, должна быть работа"
assert state_at(T0 + 300) == storage.IDLE, "пауза 121 с: простой с момента последнего ввода"

# Общая точность: расхождение не больше секунды на весь период.
assert abs(work_actual - exp) <= 1.0, f"работа расходится: ожидали {exp:.1f}, записано {work_actual:.1f}"
assert abs(work_actual + idle_actual - DURATION) <= 1.0, "в базе есть разрывы или лишнее время"

# Перекрытий быть не должно: одно и то же время не может быть записано дважды.
prev_end = None                                             # конец предыдущего отрезка
for s, e, st, _ in sorted(rows):                            # по порядку начала
    if prev_end is not None:
        assert s >= prev_end - 1e-6, f"перекрытие отрезков в {datetime.fromtimestamp(s)}"
    prev_end = e                                            # запоминаем конец

print("OK: точность учёта простоя подтверждена.")