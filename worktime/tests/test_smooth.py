"""
test_smooth.py — проверка склейки коротких переключений. Запуск: py tests\\test_smooth.py
"""

import pathlib                                              # работа с путями
import sys                                                  # изменение пути поиска модулей

ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировался reports

import reports                                              # функция smooth
from storage import WORK, IDLE                              # состояния

segs = [                                                    # chrome, короткий Word, снова chrome, простой, VS Code
    (0, 60, WORK, "chrome.exe"),                            # минута в браузере
    (60, 63, WORK, "WINWORD.EXE"),                          # 3 секунды в Word: короткое переключение
    (63, 123, WORK, "chrome.exe"),                          # ещё минута в браузере
    (123, 200, IDLE, ""),                                   # простой
    (200, 260, WORK, "Code.exe"),                           # минута в VS Code
]
res = reports.smooth(segs)                                  # сглаживаем
print(res)                                                  # выводим результат
assert res == [(0, 123, WORK, "chrome.exe"),                # короткий Word поглощён, два куска chrome склеены
               (123, 200, IDLE, ""),                        # простой не изменился
               (200, 260, WORK, "Code.exe")], res           # VS Code не изменился
print("OK: склейка работает.")