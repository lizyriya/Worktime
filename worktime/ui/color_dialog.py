"""
ui/color_dialog.py — окно выбора цвета задачи: основные и пользовательские цвета Qt слева,
ползунки тона, насыщенности и яркости справа, кнопки «Добавить» и «Взять с экрана» в одной строке.
"""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication
from PySide6.QtWidgets import (QColorDialog, QDialog, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QSlider,
                               QVBoxLayout, QWidget)  # виджеты окна

import theme                                                # цвета текущей темы

BASIC_COUNT = 48                                            # основных цветов в палитре Qt
CUSTOM_COUNT = 16                                           # пользовательских ячеек в Qt
GRID_COLUMNS = 8                                            # ячеек в ряду
SWATCH = 22                                                 # сторона квадрата цвета, пикселей
GAP = 16                                                    # отступ от краёв окна и между столбцами
GROOVE_H = 14                                               # высота цветной дорожки ползунка
HANDLE_H = 26                                               # высота ручки: выступает над дорожкой
HANDLE_W = 12                                               # ширина ручки
RAINBOW = ("qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ff0000, stop:0.17 #ffff00, "
           "stop:0.33 #00ff00, stop:0.5 #00ffff, stop:0.67 #0000ff, stop:0.83 #ff00ff, stop:1 #ff0000)")


def _slider_css(groove):
    """Стиль ползунка: цветная дорожка и светлая пустая ручка-рамка."""
    return (f"QSlider::groove:horizontal {{ height: {GROOVE_H}px; border-radius: 2px; background: {groove}; }}"
            f"QSlider::handle:horizontal {{ background: transparent; border: 2px solid #ffffff;"
            f" border-radius: 2px; width: {HANDLE_W}px; margin: {(GROOVE_H - HANDLE_H) // 2}px 0; }}")


def _gradient(start, end):
    """Горизонтальный градиент от цвета start к цвету end."""
    return f"qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {start}, stop:1 {end})"


def _pixel_at(pos):
    """Цвет пикселя экрана в точке pos."""
    screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
    g = screen.geometry()
    shot = screen.grabWindow(0, pos.x() - g.x(), pos.y() - g.y(), 1, 1)
    return QColor(shot.toImage().pixelColor(0, 0))


class ScreenPicker(QWidget):
    """Прозрачное окно поверх экрана: клик берёт цвет под курсором, Esc отменяет."""

    def __init__(self, callback):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.callback = callback                            # куда передать цвет (или None)
        self.setGeometry(QGuiApplication.primaryScreen().virtualGeometry())
        self.setWindowOpacity(0.01)                         # почти невидимо, но принимает клики
        self.setCursor(Qt.CursorShape.CrossCursor)

    def show(self):
        super().show()
        self.activateWindow()

    def mousePressEvent(self, _event):
        pos = QCursor.pos()                                 # точка, где кликнули
        self.hide()                                         # прячем окно, чтобы не попасть в снимок
        QTimer.singleShot(80, lambda: self._finish(pos))    # даём экрану перерисоваться

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._finish(None)

    def _finish(self, pos):
        self.close()
        self.callback(_pixel_at(pos) if pos is not None else None)


class ColorDialog(QDialog):
    """Окно выбора цвета задачи."""

    def __init__(self, title, start, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.color = QColor(start)
        self._busy = False                                  # защита от рекурсии при переносе значений
        self._picker = None                                 # окно выбора с экрана
        self._next_custom = 0                               # следующая пользовательская ячейка

        outer = QVBoxLayout(self)
        outer.setContentsMargins(GAP, GAP, GAP, GAP)        # отступ от краёв окна
        grid = QGridLayout()
        grid.setHorizontalSpacing(GAP)                      # такой же отступ между столбцами
        grid.setVerticalSpacing(8)
        outer.addLayout(grid)

        # --- левый столбец: палитры ---
        header = QLabel("Основные цвета")
        grid.addWidget(header, 0, 0)
        basic = QGridLayout()
        basic.setSpacing(3)
        for i in range(BASIC_COUNT):
            basic.addWidget(self._swatch(QColorDialog.standardColor(i).name()),
                            i // GRID_COLUMNS, i % GRID_COLUMNS)
        grid.addLayout(basic, 1, 0)
        grid.addWidget(QLabel("Пользовательские цвета"), 2, 0)
        self._custom_btns = []
        custom = QGridLayout()
        custom.setSpacing(3)
        for i in range(CUSTOM_COUNT):
            btn = self._swatch(QColorDialog.customColor(i).name())
            self._custom_btns.append(btn)
            custom.addWidget(btn, i // GRID_COLUMNS, i % GRID_COLUMNS)
        grid.addLayout(custom, 3, 0)

        # --- правый столбец: ползунки, образец, HTML; начинается на уровне палитры ---
        right = QVBoxLayout()
        right.setSpacing(10)
        self.hue = self._slider(359)                        # тон
        self.sat = self._slider(255)                        # насыщенность
        self.val = self._slider(255)                        # яркость
        for slider in (self.hue, self.sat, self.val):
            right.addWidget(slider)
        self.preview = QLabel()
        self.preview.setFixedHeight(56)
        right.addWidget(self.preview)
        self.html = QLineEdit()
        self.html.setMaxLength(7)
        self.html.editingFinished.connect(self._from_html)
        right.addWidget(self.html)
        right.addStretch()
        grid.addLayout(right, 1, 1, 3, 1)                   # занимает строки палитр, верх — на уровне палитры

        # --- общая нижняя строка: кнопки на одном уровне ---
        add_btn = QPushButton("Добавить")
        add_btn.clicked.connect(self._add_custom)
        grid.addWidget(add_btn, 4, 0)
        pick_btn = QPushButton("Взять с экрана")
        pick_btn.clicked.connect(self._pick_from_screen)
        grid.addWidget(pick_btn, 4, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("Отмена")
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("ОК")
        ok_btn.clicked.connect(self.accept)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(ok_btn)
        outer.addSpacing(GAP // 2)
        outer.addLayout(buttons)

        self.set_color(self.color)

    # ---------- ячейки и ползунки ----------

    def _swatch(self, hexcolor):
        """Квадрат основного или пользовательского цвета: клик выбирает его."""
        btn = QPushButton()
        btn.setFixedSize(SWATCH, SWATCH)
        self._style_swatch(btn, hexcolor)
        btn.clicked.connect(lambda _c=False, b=btn: self.set_color(QColor(b.property("swatch"))))
        return btn

    @staticmethod
    def _style_swatch(btn, hexcolor):
        """Задаёт цвет квадрата и запоминает его в свойстве."""
        btn.setProperty("swatch", hexcolor)
        btn.setToolTip(hexcolor)
        btn.setStyleSheet(f"QPushButton {{ background: {hexcolor}; border: 1px solid {theme.palette_line()};"
                          f" border-radius: 4px; padding: 0; }}"
                          f"QPushButton:hover {{ border: 2px solid {theme.accent()}; }}")

    def _slider(self, maximum):
        """Ползунок 0..maximum: высота ручки, ширина не меньше 240; при движении пересчитываем цвет."""
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, maximum)
        slider.setFixedHeight(HANDLE_H)                     # верх ползунка совпадает с верхом палитры
        slider.setMinimumWidth(240)
        slider.valueChanged.connect(self._on_slider)
        return slider

    def set_color(self, color):
        """Ставит цвет: двигает ползунки, обновляет образец и поле HTML."""
        self.color = QColor(color)
        self._busy = True
        self.hue.setValue(max(self.color.hsvHue(), 0))
        self.sat.setValue(self.color.hsvSaturation())
        self.val.setValue(self.color.value())
        self._busy = False
        self._refresh()

    def _on_slider(self, _value):
        """Движение ползунка: цвет по трём значениям."""
        if self._busy:
            return
        self.color = QColor.fromHsv(self.hue.value(), self.sat.value(), self.val.value())
        self._refresh()

    def _refresh(self):
        """Перекрашивает дорожки ползунков под текущий тон и обновляет образец."""
        h, s, v = self.hue.value(), self.sat.value(), self.val.value()
        self.hue.setStyleSheet(_slider_css(RAINBOW))
        self.sat.setStyleSheet(_slider_css(_gradient(QColor.fromHsv(h, 0, v).name(),
                                                     QColor.fromHsv(h, 255, v).name())))
        self.val.setStyleSheet(_slider_css(_gradient("#000000", QColor.fromHsv(h, s, 255).name())))
        self.preview.setStyleSheet(f"background: {self.color.name()}; border: 1px solid {theme.palette_line()};"
                                   f" border-radius: 6px;")
        self.html.setText(self.color.name())

    def _from_html(self):
        """Цвет введён вручную в поле HTML."""
        color = QColor(self.html.text())
        if color.isValid():
            self.set_color(color)
        else:
            self.html.setText(self.color.name())

    # ---------- пользовательские цвета и выбор с экрана ----------

    def _add_custom(self):
        """Добавляет текущий цвет в следующую пользовательскую ячейку."""
        idx = self._next_custom
        QColorDialog.setCustomColor(idx, self.color)
        self._style_swatch(self._custom_btns[idx], self.color.name())
        self._next_custom = (idx + 1) % CUSTOM_COUNT

    def _pick_from_screen(self):
        """Прячет окно и ждёт клика по экрану."""
        self.hide()
        self._picker = ScreenPicker(self._picked)
        self._picker.show()

    def _picked(self, color):
        """Вернулся цвет с экрана (или None при отмене)."""
        self.show()
        self.raise_()
        self.activateWindow()
        if color is not None and color.isValid():
            self.set_color(color)


def pick_task_color(parent, name, current):
    """Открывает окно выбора цвета задачи. Возвращает цвет QColor или None при отмене."""
    dlg = ColorDialog(f"Цвет задачи «{name}»", current, parent)
    if dlg.exec() and dlg.color.isValid():
        return dlg.color
    return None
