"""
last_rows.py — показывает последние записи базы, без изменений. Запуск: py tools\\last_rows.py
"""

import pathlib                                              # работа с путями
import sys                                                  # путь поиска модулей
import time                                                 # текущее время для сравнения
from datetime import datetime                               # перевод времени для вывода

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировался storage

import storage                                              # база

con = storage.connect()                                     # открываем базу
rows = con.execute("SELECT started_at, ended_at, state, app FROM segments ORDER BY id DESC LIMIT 15").fetchall()  # последние 15 записей
con.close()                                                 # базу больше не трогаем

now = time.time()                                           # текущий момент
print(f"Сейчас: {datetime.fromtimestamp(now):%d.%m %H:%M:%S}")
print(f"{'начало':>10}  {'конец':>10}  {'состояние':<8} программа")
for s, e, st, app in reversed(rows):                        # выводим по порядку времени
    print(f"{datetime.fromtimestamp(s):%H:%M:%S}  {datetime.fromtimestamp(e):%H:%M:%S}  {st:<8} {app}")
last_end = rows[0][1] if rows else 0                        # конец самой свежей записи
print(f"\nПоследняя запись закончилась {now - last_end:.0f} с назад.")
if now - last_end > 60:
    print("Запись не обновляется. Сборщик не работает или не может писать в базу.")
else:
    print("Запись обновляется. Сборщик работает.")