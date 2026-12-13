"""
test_reports.py — проверка отчётов на известном сценарии. Запуск: py tests\\test_reports.py
"""

import pathlib                                            # работа с путями
import sys                                                # изменение пути поиска модулей
import tempfile                                           # временная папка для тестовой базы
from datetime import date, datetime                       # даты и моменты времени

ROOT = pathlib.Path(__file__).resolve().parent.parent     # папка проекта
sys.path.insert(0, str(ROOT))                             # чтобы импортировались storage и reports

import storage                                            # база
import reports                                            # отчёты

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "test.db"  # тестовая база, рабочая не трогается
con = storage.connect()                                   # открываем тестовую базу


def t(y, mo, d, h, m):
    """Unix-время для местного момента."""
    return datetime(y, mo, d, h, m).timestamp()           # переводим дату и время в секунды


# Сценарий на 11 декабря: работа 09:00–10:00 в chrome, простой 10:00–11:00, работа 11:00–11:30 в Word,
# и работа 23:50–00:10, которая переходит на 12 декабря.
storage.write_span(con, t(2026, 12, 11, 9, 0), t(2026, 12, 11, 10, 0), storage.WORK, "chrome.exe")
storage.write_span(con, t(2026, 12, 11, 10, 0), t(2026, 12, 11, 11, 0), storage.IDLE)
storage.write_span(con, t(2026, 12, 11, 11, 0), t(2026, 12, 11, 11, 30), storage.WORK, "WINWORD.EXE")
storage.write_span(con, t(2026, 12, 11, 23, 50), t(2026, 12, 12, 0, 10), storage.WORK, "chrome.exe")

D1 = date(2026, 12, 11)                                   # первый день сценария
D2 = date(2026, 12, 12)                                   # второй день сценария

s1 = reports.day_summary(con, D1)                         # сводка 11 декабря
print("11 декабря:", reports.fmt_hm(s1["work_sec"]), "работа,", reports.fmt_hm(s1["idle_sec"]), "простой")
assert abs(s1["work_sec"] - (3600 + 1800 + 600)) < 1e-6   # 1 ч + 30 мин + 10 мин (23:50–00:00)
assert abs(s1["idle_sec"] - 3600) < 1e-6                  # простой 10:00–11:00
assert s1["first"] == t(2026, 12, 11, 9, 0)               # первый вход в 09:00
assert s1["last"] == t(2026, 12, 12, 0, 0)                # последний отрезок дня заканчивается в полночь
assert s1["apps"][0][0] == "chrome.exe"                   # chrome самая долгая программа (1 ч 10 мин)

s2 = reports.day_summary(con, D2)                         # сводка 12 декабря
print("12 декабря:", reports.fmt_hm(s2["work_sec"]), "работа")
assert abs(s2["work_sec"] - 600) < 1e-6                   # только хвост 00:00–00:10

hours = reports.hours_by_day(con, 2026, 12)               # данные календаря за декабрь
print("календарь:", {str(k): reports.fmt_hm(v) for k, v in hours.items()})
assert abs(hours[D1] - (3600 + 1800 + 600)) < 1e-6        # 11 декабря
assert abs(hours[D2] - 600) < 1e-6                        # 12 декабря

assert reports.fmt_hm(5400) == "1 ч 30 мин"               # проверка форматирования
assert reports.fmt_hm(300) == "5 мин"                     # меньше часа
print("OK: отчёты работают.")