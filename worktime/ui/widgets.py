"""
ui/widgets.py — полосы для вкладок: доли программ и задач, мини-график дня с полосами задач.
"""

from PySide6.QtCore import QRectF, Qt                       # прямоугольники с дробными координатами, курсор и кнопки мыши
from PySide6.QtGui import QColor, QPainter, QPalette        # рисование и цвета палитры
from PySide6.QtWidgets import QToolTip, QWidget             # подсказки и базовый виджет

import theme                                                # цвет черты ручки

import reports                                              # границы дня и форматирование времени
import ui.tooltip_text as tooltip_text                      # тексты подсказок

COLORS = ["#6aa5a0", "#e07a5f", "#3d85c6", "#f2cc8f", "#9b72aa", "#81b29a", "#e09f3e", "#8d99ae"]  # палитра программ


def show_tip(widget, text, global_pos):
    """Показывает подсказку виджета и обновляет её на ходу.
    Если подсказка уже видна, её текст меняется сразу. Иначе ставим обычную подсказку Qt, с её задержкой.
    Пустой текст прячет подсказку. Одинаковый текст повторно не трогаем, чтобы подсказка не дёргалась."""
    if text == getattr(widget, "_tip_text", None):          # текст не менялся
        return
    widget._tip_text = text                                 # запоминаем, что сейчас показываем
    widget.setToolTip(text)                                 # текст для обычной подсказки Qt (пусто — подсказки нет)
    if not text:                                            # курсор ушёл с элемента
        QToolTip.hideText()
        return
    if QToolTip.isVisible() and global_pos is not None:     # подсказка уже на экране: переносим текст на ходу
        QToolTip.showText(global_pos, text, widget)


class StripBar(QWidget):
    """Полоса, разбитая на куски пропорционально времени. Подсказка показывает название и долю куска."""

    def __init__(self, height=18):
        super().__init__()                                  # инициализация виджета
        self.items = []                                     # список (секунды, цвет, название)
        self.setFixedHeight(height)                         # высота полосы
        self.setMouseTracking(True)                         # подсказка без нажатия

    def set_items(self, items):
        """Принимает список (секунды, цвет, название). Пустые куски пропускаются."""
        self.items = [(float(s), c, n) for s, c, n in items if s > 0]  # только куски с временем
        self.update()                                       # перерисовываем

    def paintEvent(self, _event):
        """Рисует куски подряд."""
        p = QPainter(self)                                  # объект рисования
        p.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Base))  # фон полосы
        total = sum(s for s, _c, _n in self.items)          # всё время полосы
        if total > 0:                                       # есть что рисовать
            x = 0.0                                         # текущая координата
            for s, c, _n in self.items:                     # каждый кусок
                w = s / total * self.width()                # ширина куска
                p.fillRect(QRectF(x, 0, w, self.height()), QColor(c))  # закрашиваем кусок
                x += w                                      # сдвигаемся вправо
        p.end()                                             # завершаем рисование

    def mouseMoveEvent(self, event):
        """Подсказка: название, время и доля куска под курсором."""
        total = sum(s for s, _c, _n in self.items)          # всё время полосы
        text = ""                                           # по умолчанию подсказки нет
        x = event.position().x()                            # координата курсора
        acc = 0.0                                           # где начинается текущий кусок
        for s, _c, name in self.items:                      # ищем кусок под курсором
            w = s / total * self.width() if total > 0 else 0.0  # ширина куска
            if acc <= x < acc + w:                          # курсор внутри куска
                text = tooltip_text.strip_text(name, s, total)
                break
            acc += w                                        # переходим к следующему
        show_tip(self, text, event.globalPosition().toPoint())

    def leaveEvent(self, event):
        """Курсор ушёл с полосы: прячем подсказку."""
        show_tip(self, "", None)
        super().leaveEvent(event)


class DayStrip(QWidget):
    """Мини-график одного дня: полосы задач на шкале 00:00–24:00."""

    def __init__(self, height=6):
        super().__init__()                                  # инициализация виджета
        self.day = None                                     # дата
        self.bars = []                                      # полосы: (начало, конец, название, цвет), уже обрезанные по дню
        self.setFixedHeight(height)                         # высота полосы

    def set_bars(self, day, bars):
        """Задаёт день и полосы задач, попадающие в него."""
        self.day, self.bars = day, bars                     # запоминаем
        self.update()                                       # перерисовываем

    def paintEvent(self, _event):
        """Рисует полосы задач на шкале дня."""
        p = QPainter(self)                                  # объект рисования
        p.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Base))  # фон
        if self.day is not None and self.bars:              # есть что рисовать
            a, b = reports.day_bounds(self.day)             # границы дня
            w = self.width()                                # ширина полосы
            for s, e, _name, color in self.bars:            # каждая задача
                x1 = (s - a) / (b - a) * w                  # начало на шкале
                x2 = (e - a) / (b - a) * w                  # конец на шкале
                p.fillRect(QRectF(x1, 0, max(x2 - x1, 1.0), self.height()), QColor(color))
        p.end()                                             # завершаем рисование


class ResizeGrip(QWidget):
    """Ручка под таблицей: тянешь её вверх или вниз — таблица становится ниже или выше,
    всё, что под ней, сдвигается. Высота не меньше min_height."""

    def __init__(self, target, start_height=260, min_height=120):
        super().__init__()                                  # инициализация виджета
        self._target = target                               # таблица, которую меняем
        self._min = min_height                              # меньше не сделать
        self._drag_y = None                                 # где нажали кнопку мыши (глобальный y)
        self._start_h = 0                                   # высота таблицы в момент нажатия
        self._target.setFixedHeight(start_height)           # стартовая высота таблицы
        self.setFixedHeight(10)                             # полоска для захвата мышью
        self.setCursor(Qt.CursorShape.SizeVerCursor)        # курсор «двойная стрелка вверх-вниз»
        self.setToolTip("Тяните, чтобы изменить высоту таблицы")

    def mousePressEvent(self, event):
        """Начало перетаскивания: запоминаем точку и текущую высоту таблицы."""
        if event.button() == Qt.MouseButton.LeftButton:     # только левая кнопка
            self._drag_y = event.globalPosition().toPoint().y()  # глобальный y курсора
            self._start_h = self._target.height()           # стартовая высота таблицы

    def mouseMoveEvent(self, event):
        """Во время перетаскивания меняем высоту таблицы на сдвиг мыши."""
        if self._drag_y is None:                            # не тянем
            return
        dy = event.globalPosition().toPoint().y() - self._drag_y  # на сколько сдвинули мышь
        self._target.setFixedHeight(max(self._min, self._start_h + dy))  # новая высота, не меньше минимума

    def mouseReleaseEvent(self, _event):
        """Конец перетаскивания."""
        self._drag_y = None

    def paintEvent(self, _event):
        """Рисуем короткую черту по центру, чтобы ручку было видно."""
        p = QPainter(self)                                  # объект рисования
        p.setPen(QColor(theme.muted_color()))               # цвет черты как у пояснений
        mid = self.height() / 2                             # середина полоски по высоте
        p.drawLine(int(self.width() / 2 - 20), int(mid), int(self.width() / 2 + 20), int(mid))  # черта 40 px
        p.end()                                             # завершаем рисование

