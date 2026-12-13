"""
test_overlap.py — проверка, что перекрытия не задваивают время. Запуск: py tests\\test_overlap.py
"""

import pathlib                                              # работа с путями
import sys                                                  # путь поиска модулей

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировался reports

import reports                                              # функция resolve_overlaps
from storage import WORK, IDLE                              # состояния

segs = [                                                    # два отрезка накладываются на 4 секунды
    (0, 100, WORK, "chrome.exe"),                           # ранний, его конец «устарел»
    (96, 200, IDLE, ""),                                    # поздний начинается раньше конца раннего
]
res = reports.resolve_overlaps(segs)                        # убираем перекрытие
total = sum(e - s for s, e, _, _ in res)                    # суммарное время
assert res == [(0, 96, WORK, "chrome.exe"), (96, 200, IDLE, "")], res  # раньше обрезан по началу позднего
assert total == 200, f"время задвоилось: {total}"           # все 200 секунд учтены один раз

print("OK: перекрытия учитываются один раз.")