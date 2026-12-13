"""
test_db_queries.py — схема базы создаётся один раз на процесс, пропавший файл создаётся заново,
комментарии задач читаются одним запросом (без запроса на каждую задачу).
Рабочая база не трогается.
Запуск: py tests\\test_db_queries.py
"""

import os                                                   # переменные окружения
import pathlib                                              # пути
import sys                                                  # путь поиска модулей
import tempfile                                             # временные папки
import time                                                 # текущее время

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

TMP = pathlib.Path(tempfile.mkdtemp())                      # временная папка
os.environ["APPDATA"] = str(TMP)                            # на всякий случай: папка данных не рабочая

import reports                                              # границы дня
import storage                                              # база
import tasks                                                # задачи

storage.DB_FILE = TMP / "queries.db"                        # тестовая база

# --- схема создаётся один раз ---
schema_calls = []
real_schema = storage._create_schema


def counting_schema(con):
    """Считает вызовы создания схемы."""
    schema_calls.append(1)
    real_schema(con)


storage._create_schema = counting_schema
for _ in range(3):
    storage.connect().close()
assert len(schema_calls) == 1, f"схему должны создать один раз, а создали {len(schema_calls)} раз"

# --- пропавший файл создаётся заново со схемой ---
storage.DB_FILE.unlink()                                    # файл базы пропал
for suffix in ("-wal", "-shm"):                             # служебные файлы WAL тоже убираем, как при пропаже базы
    extra = storage.DB_FILE.with_name(storage.DB_FILE.name + suffix)
    if extra.exists():
        extra.unlink()
storage.connect().close()
assert len(schema_calls) == 2, "после пропажи файла схема должна создаться заново"
con = storage.connect()
con.execute("SELECT COUNT(*) FROM segments").fetchone()     # таблица на месте
con.execute("SELECT COUNT(*) FROM settings").fetchone()
con.close()
assert len(schema_calls) == 2, "при обычном подключении схему больше не создаём"

# --- таблицы задач: тоже один раз ---
ensure_calls = []
real_tables = tasks._ensure_tables


def counting_tables(con):
    """Считает создание таблиц задач."""
    ensure_calls.append(1)
    real_tables(con)


tasks._ensure_tables = counting_tables
tasks._ensured_for = None
con = storage.connect()
tasks.ensure(con)                                           # таблицы задач создаются до первой вставки
now = time.time()
for name, comment in [("Отчёт", "черновик"), ("Почта", ""), ("Код", "<b>рефакторинг</b> & тесты")]:
    tid = con.execute("INSERT INTO tasks (name, comment) VALUES (?, ?)", (name, comment)).lastrowid
    con.execute("INSERT INTO task_periods (task_id, started_at, ended_at) VALUES (?, ?, ?)",
                (tid, now - 600, now - 300))
con.commit()
for _ in range(5):
    tasks.ensure(con)
assert len(ensure_calls) == 1, f"таблицы задач должны проверяться один раз, а проверили {len(ensure_calls)} раз"

# --- комментарии задач: правильные и без запроса на каждую задачу ---
statements = []
con.set_trace_callback(statements.append)                   # запоминаем все SQL-запросы
a, b = reports.day_bounds(reports.storage.local_day(now))
summary = tasks.task_summary(con, a, b)
breakdown = tasks.task_breakdown(con, a, b)
con.set_trace_callback(None)

by_name = {item["name"]: item["comment"] for item in summary}
assert by_name == {"Отчёт": "черновик", "Почта": "", "Код": "<b>рефакторинг</b> & тесты"}, f"комментарии: {by_name}"
assert {item["name"]: item["comment"] for item in breakdown} == by_name, "разбивка должна давать те же комментарии"

per_task = [s for s in statements if "SELECT comment FROM tasks WHERE name" in s]
assert not per_task, f"запрос на каждую задачу должен исчезнуть, а их {len(per_task)}"
con.close()

print("OK: схема и таблицы задач создаются один раз, пропавший файл восстанавливается, комментарии читаются одним запросом.")
