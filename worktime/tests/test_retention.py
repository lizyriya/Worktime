"""
test_retention.py — проверка удаления данных старше года: отрезки, периоды задач, задачи без времени,
текущий период, история порога и страховочная копия. Рабочая база не трогается.
Запуск: py tests\\test_retention.py
"""

import os                                                   # переменные окружения (папка данных)
import pathlib                                              # пути
import sqlite3                                              # чтение копии базы
import sys                                                  # путь поиска модулей
import tempfile                                             # временные папки
import time                                                 # текущее время

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

TMP = pathlib.Path(tempfile.mkdtemp())                      # временная папка: база и копии
os.environ["APPDATA"] = str(TMP)                            # копии уйдут сюда, а не в рабочую папку

import actions                                              # действия, в том числе удаление старых данных
import storage                                              # база
import tasks                                                # задачи

storage.DB_FILE = TMP / "retention.db"                      # тестовая база, рабочая не трогается

DAY = 86400
NOW = time.time()
OLD = NOW - 400 * DAY                                       # больше года назад
RECENT = NOW - 10 * DAY                                     # недавно

con = storage.connect()
tasks.ensure(con)
storage.insert_segment(con, OLD, OLD + 60, storage.WORK, "old.exe")          # старый отрезок
storage.insert_segment(con, RECENT, RECENT + 60, storage.WORK, "new.exe")    # недавний отрезок
storage._ensure_limit_table(con)                            # таблица истории порога создаётся при первом обращении
con.execute("INSERT INTO idle_limit_log (changed_at, seconds) VALUES (?, ?)", (OLD - 100, 300))  # порог до границы
con.commit()


def add_task(name):
    """Создаёт задачу и возвращает её номер."""
    cur = con.execute("INSERT INTO tasks (name) VALUES (?)", (name,))
    con.commit()
    return cur.lastrowid


def add_period(tid, started, ended):
    """Добавляет период задачи; ended=None — задача идёт сейчас."""
    con.execute("INSERT INTO task_periods (task_id, started_at, ended_at) VALUES (?, ?, ?)", (tid, started, ended))
    con.commit()


add_period(add_task("Старая"), OLD, OLD + 3600)                           # только старое время
mixed = add_task("Смешанная")
add_period(mixed, OLD, OLD + 3600)                                        # старый период
add_period(mixed, RECENT, RECENT + 3600)                                  # и недавний
add_period(add_task("Текущая старая"), OLD, None)                         # идёт сейчас, начата давно
add_period(add_task("Новая"), RECENT, RECENT + 3600)                      # только недавнее
con.close()

# --- 1. штатное удаление ---
actions.delete_older_than_year()

con = storage.connect()
starts = [r[0] for r in con.execute("SELECT started_at FROM segments").fetchall()]
assert starts == [RECENT], f"в базе должен остаться только недавний отрезок, а там {starts}"

names = dict(con.execute("SELECT name, id FROM tasks").fetchall())
assert "Старая" not in names, "задача без оставшегося времени должна быть удалена"
assert {"Смешанная", "Текущая старая", "Новая"} <= set(names), f"задачи с временем должны остаться: {names}"

periods = con.execute("SELECT task_id, started_at, ended_at FROM task_periods").fetchall()
assert all(p[1] >= RECENT or p[2] is None for p in periods), "старые завершённые периоды должны быть удалены"
mixed_left = [p for p in periods if p[0] == names["Смешанная"]]
assert len(mixed_left) == 1 and mixed_left[0][1] == RECENT, "у смешанной задачи должен остаться только недавний период"
open_left = [p for p in periods if p[2] is None]
assert len(open_left) == 1 and open_left[0][0] == names["Текущая старая"], "текущий период не должен удаляться"

limit = con.execute("SELECT COUNT(*) FROM idle_limit_log").fetchone()[0]
assert limit == 1, "история порога простоя должна сохраниться"
con.close()

backups = list((TMP / "WorkTime" / "backups").glob("before-delete-*.db"))
assert len(backups) == 1, f"перед удалением должна быть одна копия, а их {len(backups)}"
bcon = sqlite3.connect(backups[0])
old_in_copy = bcon.execute("SELECT COUNT(*) FROM segments WHERE started_at < ?", (OLD + 1,)).fetchone()[0]
bcon.close()
assert old_in_copy == 1, "в копии должны остаться старые данные, чтобы их можно было вернуть"

# --- 2. если копию сделать не удалось, ничего не удаляется ---
storage.insert_segment(storage.connect(), OLD, OLD + 60, storage.WORK, "old2.exe")  # новая старая запись

def failing_backup(*_args):
    """Имитирует сбой копии."""
    raise OSError("нет места на диске")

real_backup = storage.make_backup
storage.make_backup = failing_backup
try:
    actions.delete_older_than_year()
    raise AssertionError("ошибка копии должна пробрасываться наружу")
except OSError:
    pass
finally:
    storage.make_backup = real_backup

con = storage.connect()
left = con.execute("SELECT COUNT(*) FROM segments WHERE started_at < ?", (NOW - 365 * DAY,)).fetchone()[0]
con.close()
assert left == 1, "при сбое копии старые отрезки не должны удаляться"

print("OK: старые данные удаляются, текущие периоды и история порога сохраняются, без копии ничего не удаляется.")
