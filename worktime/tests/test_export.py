"""
test_export.py — CSV содержит столбцы «нет данных» и «задачи», период ограничивает строки.
Запуск: py tests\\test_export.py
"""

import csv                                                  # чтение результата
import pathlib                                              # пути
import sys                                                  # путь поиска модулей
import tempfile                                             # временная база и файл
import time                                                 # короткая пауза
from datetime import date                                   # сегодняшняя дата

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

import exporter                                             # экспорт
import reports                                              # границы дня
import storage                                              # база
import tasks                                                # задачи

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "export.db"  # тестовая база

today = date.today()
a, b = reports.day_bounds(today)
con = storage.connect()
storage.write_span(con, a, a + 30 * 60, "nodata")           # 30 минут «нет данных» в начале дня
storage.write_span(con, a + 30 * 60, a + 60 * 60, "work", "test.exe")  # 30 минут работы
con.close()

tasks.start("Тест")                                         # задача сегодня
time.sleep(0.05)
tasks.stop()

out = pathlib.Path(tempfile.mkdtemp()) / "out.csv"
count = exporter.export_csv(str(out), today, today)         # экспорт только сегодняшнего дня
assert count == 1, f"ожидали один день, получили {count}"

with open(out, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.reader(f, delimiter=";"))              # разделитель точка с запятой
header = rows[0]
assert header == exporter.HEADER, f"заголовки не совпали: {header}"
row = rows[1]
nodata = row[header.index("нет данных, мин")]
assert nodata == "30", f"нет данных должно быть 30 мин, получили {nodata}"
assert "Тест" in row[header.index("задачи")], f"задача не попала в выгрузку: {row}"

print("OK: экспорт содержит нет данных и задачи, период учитывается.")
