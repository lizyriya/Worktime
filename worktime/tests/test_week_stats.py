"""
test_week_stats.py — итог недели: сумма работы и число дней с работой.
Запуск: py tests\\test_week_stats.py
"""

import pathlib                                              # пути
import sys                                                  # путь поиска модулей
import tempfile                                             # временная база
from datetime import date, datetime                         # даты

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

import reports                                              # статистика недели
import storage                                              # база

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "week.db"  # тестовая база
monday = date(2026, 11, 23)                                 # понедельник прошлой недели (тестовые данные)
con = storage.connect()
mon_ts = datetime.combine(monday, datetime.min.time()).timestamp()
storage.write_span(con, mon_ts + 9 * 3600, mon_ts + 10 * 3600, "work", "a.exe")          # понедельник: час
storage.write_span(con, mon_ts + 2 * 86400 + 9 * 3600, mon_ts + 2 * 86400 + 11 * 3600, "work", "a.exe")  # среда: два часа
total, days = reports.week_stats(con, monday)
con.close()
assert total == 3 * 3600, f"ожидали 3 часа, получили {total}"
assert days == 2, f"ожидали 2 рабочих дня, получили {days}"

print("OK: итог недели и число рабочих дней считаются верно.")
