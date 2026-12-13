"""
test_tooltips.py — тексты подсказок графика и полос: экранирование, поиск отрезка под курсором, разбивка задачи.
Qt не нужен: тексты собираются в ui/tooltip_text.py.
Запуск: py tests\\test_tooltips.py
"""

import pathlib                                              # пути
import sys                                                  # путь поиска модулей
from datetime import datetime                               # для фиксированного дня

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

import storage                                              # состояния
import ui.tooltip_text as tt                                # тексты подсказок

# --- экранирование ---
assert tt.escape("Отчёт <Q3> & Co") == "<html>Отчёт &lt;Q3&gt; &amp; Co</html>", "спецсимволы экранируются, текст в <html>"
assert tt.escape("a\nb") == "<html>a<br>b</html>", "переводы строк становятся <br>"
assert tt.escape("Excel & Co").startswith("<html>"), "даже без тегов текст должен быть HTML, иначе &amp; видно как есть"

# --- поиск отрезка под курсором ---
segs = [(100.0, 200.0, storage.WORK, "a.exe"), (200.0, 300.0, storage.IDLE, ""), (400.0, 500.0, storage.NODATA, "")]
starts = [s[0] for s in segs]
assert tt.find_index(starts, segs, 50.0) is None, "до первого отрезка ничего нет"
assert tt.find_index(starts, segs, 100.0) == 0, "начало отрезка входит"
assert tt.find_index(starts, segs, 199.9) == 0, "внутри первого отрезка"
assert tt.find_index(starts, segs, 200.0) == 1, "конец первого — начало второго, относится ко второму"
assert tt.find_index(starts, segs, 250.0) == 1, "внутри второго"
assert tt.find_index(starts, segs, 300.0) is None, "конец второго отрезка не входит, между отрезками пусто"
assert tt.find_index(starts, segs, 350.0) is None, "промежуток между вторым и третьим — ничего"
assert tt.find_index(starts, segs, 450.0) == 2, "третий отрезок"
assert tt.find_index(starts, segs, 999.0) is None, "после последнего отрезка ничего нет"
assert tt.find_index([], [], 5.0) is None, "пустой список не должен падать"

# --- текст над отрезком ---
day_start = datetime(2026, 12, 13, 0, 0).timestamp()
day_end = datetime(2026, 12, 14, 0, 0).timestamp()
w = (day_start + 9 * 3600, day_start + 9 * 3600 + 3725, storage.WORK, "chrome.exe")  # 1 ч 2 мин
text = tt.segment_text(w, day_end)
assert "Google Chrome" in text, f"программа должна быть в подсказке: {text}"
assert "Длительность: 1 ч 02 мин" in text, f"длительность не совпала: {text}"
assert "<br>" in text, "строки подсказки разделяются <br>"

idle = (day_end - 1800, day_end, storage.IDLE, "")
assert "24:00" in tt.segment_text(idle, day_end), "конец дня показывается как 24:00"
assert "бездействие" in tt.segment_text(idle, day_end)

nod = (day_start, day_start + 60, storage.NODATA, "")
assert "нет данных" in tt.segment_text(nod, day_end)

# программа с спецсимволами не должна ломать HTML
weird = (day_start, day_start + 60, storage.WORK, "<b>x.exe")
assert "<b>" not in tt.segment_text(weird, day_end), "имя программы экранируется"

# --- текст над полосой задачи ---
bar = (day_start + 3600, day_start + 7200, "Отчёт <Q3>", "#ff0000")
stat = {"work": 1500.0, "idle": 1200.0, "nodata": 900.0}
btext = tt.bar_text(bar, stat, day_end)
assert "Задача: Отчёт &lt;Q3&gt;" in btext, f"название задачи должно быть экранировано: {btext}"
assert "Работа: 25 мин" in btext and "Бездействие: 20 мин" in btext and "Нет данных: 15 мин" in btext
assert "<br>" in btext
no_stat = tt.bar_text(bar, None, day_end)
assert "Работа:" not in no_stat, "без статистики разбивки не должно быть"

# --- полоса долей ---
assert tt.strip_text("Excel", 0, 0) == "", "пустая полоса — без подсказки"
s = tt.strip_text("Excel", 1800, 3600)
assert s == "<html>Excel: 30 мин (50%)</html>", f"неверный текст полосы: {s}"

print("OK: подсказки экранируются, отрезок под курсором находится верно, тексты собираются.")
