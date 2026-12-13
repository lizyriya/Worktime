"""
test_tasks_manage.py — переименование, удаление задач и статистика полосы (работа, простой, нет данных).
Запуск: py tests\\test_tasks_manage.py
"""

import pathlib                                              # работа с путями
import sys                                                  # путь поиска модулей
import tempfile                                             # временная база
import time                                                 # короткая пауза
from datetime import date                                   # сегодняшняя дата

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

import reports                                              # границы дня
import storage                                              # база
import tasks                                                # задачи

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "manage.db"  # тестовая база

tasks.start("Черновик")                                     # создаём задачу
time.sleep(0.05)
tasks.stop()
tasks.set_task_color("Черновик", "#00ff00")                 # цвет, который должен сохраниться после переименования

tasks.rename_task("Черновик", "Отчёт")                      # переименование
con = storage.connect()
names = [r[0] for r in con.execute("SELECT name FROM tasks").fetchall()]
con.close()
assert "Отчёт" in names and "Черновик" not in names, f"переименование не сработало: {names}"

try:                                                        # дубликат имени должен быть отклонён
    tasks.rename_task("Отчёт", "Отчёт")
    tasks.start("Другая")
    tasks.stop()
    tasks.rename_task("Другая", "Отчёт")
    raise AssertionError("дубликат имени не отклонён")
except ValueError:
    pass

con = storage.connect()
color = dict(tasks.task_colors(con)).get("Отчёт")
con.close()
assert color == "#00ff00", f"цвет потерян при переименовании: {color}"

tasks.delete_task("Другая")                                 # удаление
con = storage.connect()
left = [r[0] for r in con.execute("SELECT name FROM tasks").fetchall()]
con.close()
assert "Другая" not in left, "задача не удалена"

con = storage.connect()
a, b = reports.day_bounds(date.today())
stats = tasks.span_stats(con, a, b)                         # статистика за сегодня (пустая или нет)
con.close()
assert set(stats) >= {"total", "work", "idle", "nodata"}, f"нет нужных полей: {stats}"
assert stats["total"] >= 0

print("OK: переименование, удаление и статистика задач работают.")
