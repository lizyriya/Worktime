"""
test_logic.py — проверка логики сборщика без реального ввода и без ожидания.
Запуск из папки проекта: py tests\\test_logic.py
"""

import pathlib                                              # работа с путями
import sys                                                  # изменение пути поиска модулей
import tempfile                                             # временная папка для тестовой базы
from datetime import datetime                               # создание точного момента времени

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта (на уровень выше tests)
sys.path.insert(0, str(ROOT))                               # чтобы импортировались storage и collector

import storage                                              # база
import collector                                            # сборщик

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "test.db"  # тестовая база во временной папке, рабочая не трогается
state = {"idle": 0.0}                                       # сюда тест пишет, сколько секунд "не было ввода"
collector.idle_seconds = lambda: state["idle"]              # подменяем чтение ввода
collector.foreground_app = lambda: "chrome.exe"             # подменяем активную программу

T = datetime(2026, 12, 11, 12, 0, 0).timestamp()            # полдень: сценарий не заденет полночь
c = collector.Collector()                                   # создаём сборщик
c.con = storage.connect()                                   # подключаемся к тестовой базе
c.floor = T                                                 # считаем, что до T всё записано
c.last_tick = T                                             # первый опрос в момент T
c.last_flush = T                                            # последнее сохранение в момент T


def at(sec, idle):
    """Задаёт простой и делает опрос в момент T + sec."""
    state["idle"] = idle                                    # сколько секунд нет ввода в этот момент
    c.tick(T + sec)                                         # один шаг сборщика


# Сценарий 1: работа 60 с, потом пользователь перестал работать. Опрос каждую секунду, как в программе.
for s in range(0, 61):
    at(s, 0)                                                # ввод есть каждую секунду
for s in range(61, 301):
    at(s, s - 60)                                           # последний ввод был в T+60, простой растёт

# Сценарий 2: пользователь вернулся, работает 10 с.
at(310, 0)                                                  # нажал клавишу через 10 с после предыдущего опроса
for s in range(311, 321):
    at(s, s - 310)                                          # работает, ввод был каждую секунду с T+310

# Сценарий 3: сон на 680 с (опросов нет, программа не работала).
at(1000, 680)                                               # компьютер проснулся, последний ввод был в T+320

# Сценарий 4: пользователь снова работает 10 с, потом выход.
at(1010, 0)                                                 # нажал клавишу
for s in range(1011, 1021):
    at(s, s - 1010)                                         # работает 10 с
c.stop(T + 1020)                                            # программа закрыта

rows = storage.segments_between(c.con, T - 1, T + 2000)     # все отрезки теста
print(f"{'начало':>8} {'конец':>8} {'состояние':>10} программа")
for s, e, st, app in rows:                                  # выводим отрезки в виде таблицы
    print(f"{s - T:8.0f} {e - T:8.0f} {st:>10} {app}")

work = sum(e - s for s, e, st, _ in rows if st == storage.WORK)     # работа
idle = sum(e - s for s, e, st, _ in rows if st == storage.IDLE)     # простой
nodata = sum(e - s for s, e, st, _ in rows if st == storage.NODATA) # нет данных (сон)

assert abs(work - 80) < 1e-6, f"работа: ожидали 80 с, получили {work}"          # 60 + 10 + 10
assert abs(idle - 260) < 1e-6, f"простой: ожидали 260 с, получили {idle}"       # 250 + 10
assert abs(nodata - 680) < 1e-6, f"нет данных: ожидали 680 с, получили {nodata}"  # сон
print("OK: логика работает. Работа 80 с, простой 260 с, нет данных 680 с.")