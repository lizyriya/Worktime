"""
test_recent.py — проверка списка недавних задач. Запуск: py tests\\test_recent.py
"""

import pathlib                                              # работа с путями
import sys                                                  # путь поиска модулей
import tempfile                                             # временная база
import time                                                 # короткие паузы между задачами

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

import storage                                              # база
import tasks                                                # задачи

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "recent.db"  # тестовая база

tasks.start("A"); time.sleep(0.05)                          # работаем над A
tasks.start("B"); time.sleep(0.05)                          # переключаемся на B
tasks.start("A"); time.sleep(0.05)                          # возвращаемся к A
tasks.stop()                                                # завершаем всё

con = storage.connect()                                     # база для чтения
names = [n for n, _ in tasks.recent_tasks(con)]             # список задач по порядку
con.close()                                                 # базу закрываем

assert names == ["A", "B"], f"ожидали ['A', 'B'], получили {names}"  # A работали последней
print("OK: список недавних задач в правильном порядке.")