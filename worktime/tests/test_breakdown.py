"""
test_breakdown.py — проверка разбивки задачи на работу, простой и нет данных. Запуск: py tests\\test_breakdown.py
"""

import pathlib                                              # работа с путями
import sys                                                  # путь поиска модулей
import tempfile                                             # временная база
from datetime import datetime                               # точный момент начала

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

import storage                                              # база
import tasks                                                # задачи

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "breakdown.db"  # тестовая база
T0 = datetime(2026, 12, 12, 9, 0, 0).timestamp()            # начало сценария

con = storage.connect()                                     # открываем тестовую базу
tasks.ensure(con)                                           # создаём таблицы задач
con.execute("INSERT INTO tasks (name) VALUES ('X')")        # задача X
con.execute("INSERT INTO task_periods (task_id, started_at, ended_at) VALUES (1, ?, ?)",
            (T0, T0 + 120))                                 # задача шла 120 секунд
con.commit()                                                # сохраняем

storage.write_span(con, T0, T0 + 60, storage.WORK, "chrome.exe")   # 60 с работы
storage.write_span(con, T0 + 60, T0 + 90, storage.NODATA)          # 30 с сна внутри задачи
storage.write_span(con, T0 + 90, T0 + 100, storage.IDLE)           # 10 с простоя

rows = tasks.task_breakdown(con, T0 - 10, T0 + 200)         # разбивка за сценарий
con.close()                                                 # базу закрываем
assert len(rows) == 1, f"ожидали одну задачу, получили {len(rows)}"
r = rows[0]                                                 # единственная задача
assert abs(r["total"] - 120) < 1e-6, f"всего: {r['total']}"        # задача шла 120 с
assert abs(r["work"] - 60) < 1e-6, f"работа: {r['work']}"          # 60 с работы
assert abs(r["idle"] - 10) < 1e-6, f"простой: {r['idle']}"         # 10 с простоя
assert abs(r["nodata"] - 50) < 1e-6, f"нет данных: {r['nodata']}"  # 30 с сна + 20 с без записи
print("OK: разбивка задачи считается правильно.")