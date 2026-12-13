"""
test_task_bars.py — проверка, что периоды задач попадают на график дня с выбранным цветом.
Запуск: py tests\\test_task_bars.py
"""

import pathlib                                              # работа с путями
import sys                                                  # путь поиска модулей
import tempfile                                             # временная база
import time                                                 # короткая пауза, чтобы период был ненулевой
from datetime import date                                   # сегодняшняя дата

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

import reports                                              # границы дня
import storage                                              # база
import tasks                                                # задачи

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "bars.db"  # тестовая база, рабочая не трогается

tasks.start("Отчёт")                                        # начинаем задачу
time.sleep(0.1)                                             # даём периоду ненулевую длину
tasks.stop()                                                # завершаем задачу
tasks.set_task_color("Отчёт", "#ff0000")                    # выбираем цвет

con = storage.connect()                                     # база для чтения
a, b = reports.day_bounds(date.today())                     # границы сегодняшнего дня
bars = tasks.day_task_bars(con, a, b)                       # полосы задач за день
con.close()                                                 # базу закрываем

assert len(bars) == 1, f"ожидали одну полосу, получили {len(bars)}"  # одна задача — одна полоса
assert bars[0][2] == "Отчёт", "название задачи не совпало"
assert bars[0][3] == "#ff0000", f"цвет не совпал: {bars[0][3]}"      # выбранный цвет применён
print("OK: задачи отображаются на графике с выбранным цветом.")