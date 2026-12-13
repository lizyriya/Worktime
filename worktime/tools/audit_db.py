"""
audit_db.py — проверка реальной базы на ошибки учёта. База не меняется.
Ищет перекрывающиеся отрезки (время записано дважды), пустые отрезки и большие разрывы.
Запуск: py tools\\audit_db.py
"""

import pathlib                                              # работа с путями
import sys                                                  # путь поиска модулей
from datetime import datetime                               # перевод времени для вывода

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировался storage

import storage                                              # база

con = storage.connect()                                     # открываем реальную базу
rows = con.execute("SELECT started_at, ended_at, state, app FROM segments ORDER BY started_at").fetchall()  # все отрезки
con.close()                                                 # базу больше не трогаем

print(f"Отрезков в базе: {len(rows)}")
empty = [r for r in rows if r[1] <= r[0]]                   # отрезки нулевой или отрицательной длины
print(f"Пустых или некорректных отрезков: {len(empty)}")

overlaps = []                                               # перекрытия: (начало, конец предыдущего, состояние, программа)
gaps = []                                                   # разрывы: (конец, начало следующего)
overlap_sec = 0.0                                           # сколько секунд записано дважды
gap_sec = 0.0                                               # сколько секунд не записано вовсе
max_end = None                                              # самый поздний конец среди уже просмотренных отрезков

for s, e, st, app in rows:                                  # проходим по отрезкам по порядку начала
    if max_end is not None:                                 # есть предыдущие отрезки
        if s < max_end - 1e-6:                              # начало раньше конца предыдущего: перекрытие
            overlaps.append((s, max_end, st, app))          # запоминаем
            overlap_sec += max_end - s                      # считаем дважды записанное время
        elif s - max_end > 5:                               # пауза больше 5 секунд: разрыв
            gaps.append((max_end, s))                       # запоминаем
            gap_sec += s - max_end                          # считаем пропавшее время
    max_end = e if max_end is None else max(max_end, e)     # обновляем самый поздний конец

print(f"Перекрытий: {len(overlaps)}, записано дважды: {overlap_sec / 60:.1f} мин")
print(f"Разрывов больше 5 с: {len(gaps)}, не записано: {gap_sec / 60:.1f} мин")

def show(ts):
    """Местное время для вывода."""
    return datetime.fromtimestamp(ts).strftime("%d.%m %H:%M:%S")  # дата и время в привычном виде

if overlaps:                                                # если перекрытия есть
    print("\nПервые перекрытия (начало отрезка, конец предыдущего, состояние, программа):")
    for s, prev_end, st, app in overlaps[:10]:              # показываем первые десять
        print(f"  {show(s)}  предыдущий отрезок до {show(prev_end)}  {st}  {app}")
    print("\nПерекрытия значат, что часть времени посчитана дважды. Обычно это следы запуска "
          "нескольких копий программы до появления защиты. Пришлите этот вывод, и я подскажу, как исправить данные.")
else:
    print("\nOK: перекрытий нет, время в базе записано один раз.")