"""
exporter.py — экспорт истории в CSV за выбранный период. Одна строка на день, в который был учёт.
Столбцы: работа, простой, нет данных, порог простоя, программы и задачи с их временем.
"""

import csv                                                  # запись CSV-файла
from datetime import date, timedelta                        # даты и шаг в один день

import reports                                              # сводка дня, порог, форматирование
import storage                                              # база
import tasks                                                # сводка по задачам за день
from app_names import pretty_name                           # понятные названия программ

HEADER = ["дата", "работа, мин", "бездействие, мин", "нет данных, мин", "начало работы",
          "конец работы", "порог бездействия", "программы", "задачи"]  # заголовки столбцов


def export_csv(path, d_from=None, d_to=None):
    """Записывает историю за период. Без границ — вся история. Возвращает число записанных дней.
    Если за период нет данных, файл не создаётся и возвращается 0."""
    con = storage.connect()                                 # база для чтения
    rows = []                                               # строки будущего файла
    try:
        oldest = storage.oldest_start(con)                  # самый ранний момент в базе
        if oldest is None:                                  # база пустая
            return 0
        day = storage.local_day(oldest)                     # первый день с данными
        if d_from is not None and d_from > day:             # начало периода позже
            day = d_from
        last = date.today()                                 # до сегодня по умолчанию
        if d_to is not None and d_to < last:                # конец периода раньше сегодня
            last = d_to
        while day <= last:                                  # дни периода по порядку
            s = reports.day_summary(con, day)               # сводка дня
            a, b = reports.day_bounds(day)                  # границы дня
            task_rows = tasks.task_summary(con, a, b)       # задачи за день
            if s["work_sec"] or s["idle_sec"] or s["nodata_sec"] or task_rows:  # в этот день был учёт
                apps = "; ".join(f"{pretty_name(app)} {reports.fmt_hm(sec)}"
                                 for app, sec in s["apps"])
                task_text = "; ".join(f"{t['name']} {reports.fmt_hm(t['work'])}" for t in task_rows)
                threshold = reports.threshold_line(con, day).replace("Порог бездействия: ", "")
                rows.append([
                    day.isoformat(),                        # дата ГГГГ-ММ-ДД
                    round(s["work_sec"] / 60),              # работа, минуты
                    round(s["idle_sec"] / 60),              # простой, минуты
                    round(s["nodata_sec"] / 60),            # нет данных, минуты
                    reports.fmt_clock(s["first"]),          # первый вход
                    reports.fmt_clock(s["last"]),           # последний вход
                    threshold,                              # порог простоя за день
                    apps,                                   # программы
                    task_text,                              # задачи и их время
                ])
            day += timedelta(days=1)                        # следующий день
    finally:
        con.close()                                         # базу закрываем всегда
    if not rows:                                            # данных за период нет: файл не создаём
        return 0
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # BOM нужен, чтобы Excel понял кириллицу
        writer = csv.writer(f, delimiter=";")               # точка с запятой для русского Excel
        writer.writerow(HEADER)                             # заголовки
        writer.writerows(rows)                              # строки дней
    return len(rows)
