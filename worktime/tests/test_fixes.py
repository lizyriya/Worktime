"""
test_fixes.py — бездействие после выскочившего окна, забытая задача, правка сессий, восстановление из копии.
Запуск: py tests\\test_fixes.py
"""
import os
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
os.environ["APPDATA"] = tempfile.mkdtemp()                  # база и копии во временной папке

import actions
import collector
import storage
import tasks

# 1. Ввода нет с 60-й секунды, на 170-й выскочило другое окно: всё после 60-й секунды — бездействие.
t0 = time.mktime((2026, 1, 15, 12, 0, 0, 0, 0, -1))
c = collector.Collector()
c.con = storage.connect()
c.last_tick, c.floor = t0 - 1, t0
for i in range(400):
    collector.idle_seconds = lambda i=i: max(0, i - 60)
    collector.foreground_app = lambda i=i: "word.exe" if i < 170 else "popup.exe"
    c.tick(t0 + i)
c.stop(t0 + 400)
rows = storage.segments_between(c.con, t0, t0 + 500)
work = sum(e - s for s, e, st, _ in rows if st == storage.WORK)
assert work == 60, f"работа должна быть 60 с, а не {work}: {rows}"

# 2. Долгий перерыв в идущей задаче.
now = time.time()
con = storage.connect()
tasks.ensure(con)
tasks.start("Отчёт")
pid = tasks.active(con)[0]
con.execute("UPDATE task_periods SET started_at = ? WHERE id = ?", (now - 10000, pid))
con.commit()
storage.write_span(con, now - 10000, now - 9000, "work", "a.exe")
storage.write_span(con, now - 100, now - 50, "work", "a.exe")
found = tasks.long_break(con)
assert found and abs(found[2] - (now - 9000)) < 1 and abs(found[3] - (now - 100)) < 1, found
tasks.close_at_break(pid, found[2], found[3])
assert tasks.long_break(con) is None
first, second = tasks.periods(con, now - 20000, now + 10)
assert abs(first[3] - (now - 9000)) < 1 and abs(second[2] - (now - 100)) < 1

summary = tasks.task_summary(con, now - 20000, now + 10)[0]
assert abs(summary["work"] - 1050) < 1, f"работа по задаче: {summary}"

# 3. Правка сессий: пересечение отклоняется, перенос в другую задачу работает.
try:
    tasks.update_period(first[0], "Отчёт", first[2], now - 10)
    raise AssertionError("пересечение не отклонено")
except ValueError:
    pass
tasks.update_period(first[0], "Письма", first[2], first[3] - 600)
assert tasks.periods(con, now - 20000, now + 10)[0][1] == "Письма"

# 4. Восстановление из копии и продолжение сбора после него.
backup = actions.backup_now()
tasks.delete_period(first[0])
c.con = storage.connect()
c.tick(t0 + 500)
safety = actions.restore_backup(backup)
assert safety.name.startswith("before-restore-") and backup.exists()
assert len(tasks.periods(con, now - 20000, time.time() + 10)) == 2, "удалённая сессия не вернулась"
c.tick(time.time())
c.stop()
assert storage.integrity_ok()[0]

# 5. Повторный запуск не плодит сессии, перед удалением задачи создаётся копия.
tasks.start("Дубль")
count = len(tasks.periods(con, 0, time.time() + 10))
tasks.start("Дубль")
assert len(tasks.periods(con, 0, time.time() + 10)) == count, "повторный запуск открыл новую сессию"
actions.delete_task("Дубль")
assert any(p.name.startswith("before-task-delete-") for p, _kind in storage.list_backups())

print("OK: бездействие, долгий перерыв, правка сессий и восстановление работают.")
