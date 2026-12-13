"""
test_pause.py — пауза учёта: во время паузы отрезки не пишутся, после паузы промежуток попадает в «нет данных».
Запуск из папки проекта: py tests\\test_pause.py
"""

import pathlib                                              # работа с путями
import sys                                                  # изменение пути поиска модулей
import tempfile                                             # временная папка для тестовой базы
from datetime import datetime                               # создание точного момента времени

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта (на уровень выше tests)
sys.path.insert(0, str(ROOT))                               # чтобы импортировались storage и collector

import storage                                              # база
import collector                                            # сборщик

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "test.db"  # тестовая база во временной папке
collector.idle_seconds = lambda: 0.0                        # ввод есть всё время
collector.foreground_app = lambda: "chrome.exe"             # активная программа одна

T = datetime(2026, 12, 11, 12, 0, 0).timestamp()            # полдень: сценарий не заденет полночь
c = collector.Collector()                                   # создаём сборщик
c.con = storage.connect()                                   # подключаемся к тестовой базе
c.floor = T                                                 # до T всё записано
c.last_tick = T                                             # первый опрос в момент T
c.last_flush = T                                            # последнее сохранение в момент T


def at(sec):
    """Делает опрос в момент T + sec."""
    c.tick(T + sec)                                         # один шаг сборщика


for s in range(0, 31):                                      # 30 с работы
    at(s)
c.paused = True                                             # включаем паузу
for s in range(31, 91):                                     # 60 с паузы, хотя ввод есть
    at(s)
c.paused = False                                            # выключаем паузу
for s in range(91, 101):                                    # 10 с работы
    at(s)
c.stop(T + 100)                                             # штатная остановка

rows = storage.segments_between(c.con, T, T + 200)          # все отрезки за тест
work = sum(e - s for s, e, st, _ in rows if st == storage.WORK)
nodata = sum(e - s for s, e, st, _ in rows if st == storage.NODATA)
pause_work = [r for r in rows if r[2] == storage.WORK and r[0] < T + 91 and r[1] > T + 31]

assert not pause_work, f"во время паузы записана работа: {pause_work}"  # в паузе работы быть не должно
assert abs(nodata - 60) <= 1, f"пауза должна стать «нет данных» на 60 с, получилось {nodata}"
assert abs(work - 40) <= 2, f"работа до и после паузы ~40 с, получилось {work}"
print("OK: пауза не пишет работу и попадает в «нет данных».")
