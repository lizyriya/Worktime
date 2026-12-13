"""
repair_db.py — убирает перекрытия из реальной базы.
Без параметров только показывает, что изменится. С --apply делает копию и записывает исправленные данные.
Перед --apply полностью закройте WorkTime через настройки → «Закрыть программу».
Запуск: py tools\\repair_db.py           — показать
        py tools\\repair_db.py --apply   — исправить
"""

import pathlib                                              # работа с путями
import sys                                                  # аргументы командной строки и путь поиска модулей

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались storage и reports

import reports                                              # функция resolve_overlaps
import storage                                              # база

APPLY = "--apply" in sys.argv                               # записывать ли изменения

con = storage.connect()                                     # открываем базу
rows = con.execute("SELECT started_at, ended_at, state, app FROM segments ORDER BY started_at").fetchall()  # все отрезки
fixed = reports.resolve_overlaps(rows)                      # отрезки без перекрытий

def total(segs, state):
    """Сумма длительностей отрезков заданного состояния, в часах."""
    return sum(e - s for s, e, st, _ in segs if st == state) / 3600  # секунды переводим в часы

print(f"Сейчас:     записей {len(rows)}, работа {total(rows, storage.WORK):.2f} ч, простой {total(rows, storage.IDLE):.2f} ч")
print(f"После:      записей {len(fixed)}, работа {total(fixed, storage.WORK):.2f} ч, простой {total(fixed, storage.IDLE):.2f} ч")

if not APPLY:                                               # режим только показа
    con.close()                                             # базу не трогаем
    print("\nЭто только проверка. Для записи запустите: py tools\\repair_db.py --apply")
    sys.exit(0)                                             # выходим без изменений

backup = storage.make_backup()                              # копия базы перед записью
print(f"\nСделана копия: {backup}")

try:
    con.execute("DELETE FROM segments")                     # удаляем все отрезки
    con.executemany(                                        # записываем исправленные
        "INSERT INTO segments (started_at, ended_at, state, app) VALUES (?, ?, ?, ?)",
        [(s, e, st, app) for s, e, st, app in fixed],       # кортежи в нужном порядке колонок
    )
    con.commit()                                            # фиксируем одной транзакцией
    print("OK: данные исправлены.")
except Exception as exc:                                    # если что-то пошло не так
    con.rollback()                                          # откатываем, база остаётся прежней
    print(f"Ошибка, изменения отменены: {exc}")
finally:
    con.close()                                             # базу закрываем всегда