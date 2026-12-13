"""
test_smoke_ui.py — все экраны создаются и обновляются в светлой и тёмной теме без ошибок.
Окна не показываются (платформа offscreen), поэтому подходит для проверки перед сборкой.
Запуск: py tests\\test_smoke_ui.py
"""

import os                                                   # переменные окружения
import pathlib                                              # пути
import sys                                                  # путь поиска модулей
import tempfile                                             # временная база

os.environ["QT_QPA_PLATFORM"] = "offscreen"                 # окна не показываем на экране
ROOT = pathlib.Path(__file__).resolve().parent.parent       # папка проекта
sys.path.insert(0, str(ROOT))                               # чтобы импортировались модули проекта

from PySide6.QtWidgets import QApplication                  # приложение Qt

import storage                                              # база
import theme                                                # тема

storage.DB_FILE = pathlib.Path(tempfile.mkdtemp()) / "smoke.db"  # тестовая база, рабочая не трогается

app = QApplication.instance() or QApplication([])           # приложение Qt нужно для виджетов
from ui.main_window import MainWindow                       # главное окно со всеми вкладками

window = MainWindow()                                       # создаём все экраны
for dark in (True, False, True, False):                     # переключаем тему туда и обратно
    theme.apply(app, dark)                                  # применяем тему
    assert theme.DARK == dark, "тема не переключилась"
    window.refresh_all()                                    # обновляем все экраны в новой теме

assert theme.palette_css("title"), "нет стиля заголовка"    # общий стиль подписей задан
assert theme.day_button_css(True), "нет стиля дня с работой"

print("OK: все экраны работают в светлой и тёмной теме.")
