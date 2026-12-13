"""
test_settings.py — проверка порога простоя и строки про порог. Запуск: py tests\\test_settings.py
"""

import pathlib                                              # работа с путями
import sys                                                  # изменение пути поиска модулей
import tempfile                                             # временная папка для тестовой базы
from datetime import date                                   # сегодняшняя дата

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались storage и reports

import storage                                              # база
import reports                                              # строка про порог

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "test.db"  # тестовая база, рабочая не трогается
con = storage.connect()                                     # открываем тестовую базу

assert storage.get_idle_limit(con) == 120                   # по умолчанию 2 минуты
storage.set_idle_limit(con, 300)                            # меняем на 5 минут
assert storage.get_idle_limit(con) == 300                   # новое значение действует
storage.set_idle_limit(con, 300)                            # повторная запись того же значения
assert len(storage.idle_limit_changes(con, 0, 1e12)) == 1   # одинаковое значение не записывается

line = reports.threshold_line(con, date.today())            # строка про порог за сегодня
print(line)                                                 # выводим для наглядности
assert "2 мин" in line and "5 мин" in line                  # видно и старое, и новое значение
print("OK: порог простоя работает.")