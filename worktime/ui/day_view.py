"""
ui/day_view.py — экран дня: сводка, 24-часовой график с масштабом, полосы задач с подсказками.
Цвета: работа — бирюзовый, простой — серый, нет данных (сон, выключение) — фон графика.
"""

from datetime import date, datetime, timedelta              # даты и разница между ними
from datetime import time as clock                          # время суток для подписей
from time import time as now_ts                             # текущий момент в секундах

from PySide6.QtCore import QRectF, Qt, Signal               # прямоугольники, флаги, сигналы
from PySide6.QtGui import QColor, QPainter, QPalette, QPen  # цвета, палитра и рисование
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)  # виджеты

import reports                                              # сводка, отрезки, форматирование
import storage                                              # база
import tasks                                                # полосы задач и статистика
import theme                                                # фон графика в выбранной теме
import ui.tooltip_text as tooltip_text                      # тексты подсказок графика
from app_names import pretty_name                           # понятные названия программ
from storage import WORK, IDLE                              # два состояния для цвета и подписей
from ui.widgets import show_tip                             # показ подсказки, которая обновляется на ходу

WORK_COLOR = QColor("#6aa5a0")                              # бирюзовый для работы
IDLE_COLOR = QColor("#cfd2da")                              # серый для простоя
TEXT = QColor("#333842")                                    # основной текст
GRID = QColor("#c5c8d1")                                    # линии делений
LEFT, RIGHT = 14, 14                                        # отступы графика
BAR_TOP, BAR_H = 26, 56                                     # верх и высота полосы
BAND_Y, BAND_H = BAR_TOP - 14, 9                            # полоса задач над основной полосой
WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MIN_ZOOM, MAX_ZOOM = 1.0, 24.0                              # пределы масштаба
ZOOM_STEP = 1.25                                            # шаг масштаба
WORK_HEX, IDLE_HEX, TASK_HEX = "#6aa5a0", "#cfd2da", "#e07a5f"  # цвета миниатюр в строках значений


def state_color(state):
    """Цвет состояния. «Нет данных» — цвет фона графика, то есть белый в светлой теме."""
    if state == WORK:
        return WORK_COLOR
    if state == IDLE:
        return IDLE_COLOR
    return QColor(theme.PAPER)


def sample_box(color_hex):
    """Миниатюра цвета: маленький квадрат с тонкой рамкой. Цвет меняется через set_sample."""
    sample = QLabel()
    sample.setFixedSize(14, 14)
    set_sample(sample, color_hex)
    return sample


def set_sample(sample, color_hex):
    """Задаёт цвет миниатюры."""
    sample.setStyleSheet(f"background:{color_hex}; border:1px solid #7a7f8c; border-radius:2px;")  # тёмная обводка во всех темах


def value_row(sample, label, extra=None, fill=False):
    """Строка «миниатюра цвета — значение». fill=True: последний элемент тянется до края окна."""
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addWidget(sample)                                   # миниатюра цвета
    row.addWidget(label)                                    # значение
    if extra is not None:                                   # дополнительный элемент (например, рамка порога)
        row.addWidget(extra)
    if fill:                                                # растягиваем последний элемент на всю ширину
        row.setStretch(row.count() - 1, 1)
    else:                                                   # иначе прижимаем элементы к левому краю
        row.addStretch()
    return row


class Timeline(QWidget):
    """Полоса 00:00–24:00 с отрезками и полосой задач. Ширину задаёт контейнер."""

    zoom_requested = Signal(int)                            # Ctrl + колесо: +1 приблизить, -1 отдалить

    def __init__(self):
        super().__init__()
        self.segments = []                                  # отрезки дня
        self._starts = []                                   # начала отрезков по порядку: для быстрого поиска под курсором
        self.bars = []                                      # полосы задач: (начало, конец, название, цвет)
        self.bar_stats = []                                 # статистика каждой полосы: работа, простой, нет данных
        self.day = None                                     # дата
        self.start = 0.0                                    # 00:00 дня
        self.end = 1.0                                      # конец дня
        self.zoom = 1.0                                     # масштаб
        self.setMouseTracking(True)                         # подсказки без нажатия кнопки

    def set_data(self, day, segments, start, end, bars=None, bar_stats=None):
        """Принимает данные дня и перерисовывает график."""
        self.day, self.segments = day, segments
        self._starts = [seg[0] for seg in segments]         # отрезки идут по порядку начала и не перекрываются
        self.start, self.end = start, end
        self.bars = bars or []
        self.bar_stats = bar_stats or []
        self.update()

    def set_zoom(self, zoom):
        """Меняет масштаб и перерисовывает."""
        self.zoom = zoom
        self.update()

    def _width(self):
        """Ширина полосы в пикселях (не меньше 1)."""
        return max(1, self.width() - LEFT - RIGHT)

    def _x(self, ts):
        """Координата X для момента времени."""
        return LEFT + (ts - self.start) / (self.end - self.start) * self._width()

    def _step_minutes(self):
        """Шаг подписей в минутах: при приближении подписи становятся чаще."""
        if self.zoom < 2:
            return 120
        if self.zoom < 4:
            return 60
        if self.zoom < 8:
            return 30
        if self.zoom < 16:
            return 15
        return 5

    def _ticks(self):
        """Список (минуты от полуночи, unix-время) для делений."""
        ticks = []
        step = self._step_minutes()
        for m in range(0, 1441, step):
            if m == 1440:
                ts = self.end
            else:
                ts = datetime.combine(self.day, clock(m // 60, m % 60)).timestamp()
            ticks.append((m, ts))
        return ticks

    def paintEvent(self, event):
        """Рисует график. Qt вызывает метод сам."""
        if self.day is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paper = QColor(theme.PAPER)                         # фон графика в выбранной теме
        p.fillRect(self.rect(), paper)                      # фон всего виджета
        w = self._width()
        p.fillRect(QRectF(LEFT, BAR_TOP, w, BAR_H), paper)  # полоса по умолчанию: записи нет
        for s, e, st, _app in self.segments:                # каждый отрезок дня
            x1, x2 = self._x(s), self._x(e)
            p.fillRect(QRectF(x1, BAR_TOP, max(x2 - x1, 0.5), BAR_H), state_color(st))
        for s, e, _name, color in self.bars:                # полосы задач над графиком
            x1, x2 = self._x(s), self._x(e)
            p.fillRect(QRectF(x1, BAND_Y, max(x2 - x1, 1.0), BAND_H), QColor(color))
        p.setPen(QPen(GRID, 1))
        p.drawRect(QRectF(LEFT, BAR_TOP, w, BAR_H))
        metrics = p.fontMetrics()
        last_right = -1e9
        for m, ts in self._ticks():                         # деления и подписи
            x = self._x(ts)
            p.setPen(QPen(GRID, 1))
            p.drawLine(int(x), BAR_TOP + BAR_H, int(x), BAR_TOP + BAR_H + 6)
            label = "24:00" if m == 1440 else f"{m // 60:02d}:{m % 60:02d}"
            tw = metrics.horizontalAdvance(label)
            tx = x - tw / 2
            if tx < last_right + 6:                         # наложилась бы на предыдущую
                continue
            tx = min(max(tx, 0), self.width() - tw)
            p.setPen(QColor(theme.muted_color()))           # подписи часов — цвет второстепенного текста
            p.drawText(int(tx), BAR_TOP + BAR_H + 24, label)
            last_right = tx + tw
        now = now_ts()
        if self.start <= now <= self.end:                   # показываем сегодня: метка «сейчас»
            x = self._x(now)
            p.setPen(QPen(QColor(theme.accent()), 2))       # текущее время — акцентным цветом
            p.drawLine(int(x), BAR_TOP - 6, int(x), BAR_TOP + BAR_H + 6)
        p.end()

    def mouseMoveEvent(self, event):
        """Подсказка: над полосой задачи — сведения о задаче, над графиком — состояние."""
        if self.day is None:
            return
        pos = event.position()
        gpos = event.globalPosition().toPoint()             # где показывать подсказку на экране
        ts = self.start + (pos.x() - LEFT) / self._width() * (self.end - self.start)
        text = ""                                           # по умолчанию подсказки нет
        if BAND_Y <= pos.y() <= BAND_Y + BAND_H:            # курсор над полосой задач
            for i, bar in enumerate(self.bars):
                if bar[0] <= ts < bar[1]:
                    stat = self.bar_stats[i] if i < len(self.bar_stats) else None
                    text = tooltip_text.bar_text(bar, stat, self.end)
                    break
        else:                                               # курсор над графиком: отрезок под курсором
            i = tooltip_text.find_index(self._starts, self.segments, ts)
            if i is not None:
                text = tooltip_text.segment_text(self.segments[i], self.end)
        show_tip(self, text, gpos)

    def leaveEvent(self, event):
        """Курсор ушёл с графика: прячем подсказку."""
        show_tip(self, "", None)
        super().leaveEvent(event)

    def wheelEvent(self, event):
        """Ctrl + колесо меняет масштаб, обычное колесо уходит в прокрутку."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
        else:
            event.ignore()


class DayView(QWidget):
    """Экран дня: навигация, сводка, масштаб, график и список программ."""

    def __init__(self):
        super().__init__()
        self.day = date.today()
        self.today = self.day                               # чтобы заметить наступление нового дня
        self.zoom = 1.0
        root = QVBoxLayout(self)

        nav = QHBoxLayout()
        self.prev_btn = QPushButton("←")
        self.prev_btn.setFixedWidth(40)
        self.date_lbl = QLabel()
        theme.tag(self.date_lbl, "heading")
        self.today_btn = QPushButton("Сегодня")
        self.next_btn = QPushButton("→")
        self.next_btn.setFixedWidth(40)
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.date_lbl, 1)
        nav.addWidget(self.today_btn)
        nav.addWidget(self.next_btn)
        self.prev_btn.clicked.connect(lambda: self.shift(-1))
        self.next_btn.clicked.connect(lambda: self.shift(1))
        self.today_btn.clicked.connect(lambda: self.show_day(date.today()))
        root.addLayout(nav)

        self.health_lbl = QLabel()                          # предупреждение, если сборщик не пишет
        theme.tag(self.health_lbl, "error")
        self.health_lbl.setWordWrap(True)
        root.addWidget(self.health_lbl)

        # Крупная строка работы со значком цвета. Под ней серым — когда была первая и последняя активность.
        self.work_lbl = QLabel()
        theme.tag(self.work_lbl, "title")
        root.addLayout(value_row(sample_box(WORK_HEX), self.work_lbl))

        self.span_lbl = QLabel()
        theme.tag(self.span_lbl, "muted")
        root.addWidget(self.span_lbl)

        self.idle_sample = sample_box(IDLE_HEX)             # миниатюра простоя
        self.idle_lbl = QLabel()
        self.threshold_lbl = QLabel()                       # порог простоя в рамке, тянется до края
        theme.tag(self.threshold_lbl, "framed")
        root.addLayout(value_row(self.idle_sample, self.idle_lbl, self.threshold_lbl, fill=True))

        self.nodata_sample = sample_box(WORK_HEX)           # цвет задаётся в refresh по текущей теме
        self.nodata_lbl = QLabel()
        root.addLayout(value_row(self.nodata_sample, self.nodata_lbl))

        task_lbl = QLabel("Задача (цвет можно изменить)")  # строка задач: тянется на всю ширину
        root.addLayout(value_row(sample_box(TASK_HEX), task_lbl, fill=True))

        zoom_row = QHBoxLayout()
        zoom_row.addWidget(QLabel("Масштаб графика:"))
        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setFixedWidth(40)
        self.zoom_out_btn.clicked.connect(lambda: self.change_zoom(1 / ZOOM_STEP))
        self.zoom_lbl = QLabel("100%")
        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setFixedWidth(40)
        self.zoom_in_btn.clicked.connect(lambda: self.change_zoom(ZOOM_STEP))
        self.zoom_reset_btn = QPushButton("Сбросить")
        self.zoom_reset_btn.clicked.connect(lambda: self.set_zoom(1.0))
        zoom_row.addWidget(self.zoom_out_btn)
        zoom_row.addWidget(self.zoom_lbl)
        zoom_row.addWidget(self.zoom_in_btn)
        zoom_row.addWidget(self.zoom_reset_btn)
        hint = QLabel("Ctrl + колесо мыши тоже меняет масштаб")
        theme.tag(hint, "muted")
        zoom_row.addWidget(hint)
        zoom_row.addStretch()
        root.addLayout(zoom_row)

        self.timeline = Timeline()
        self.timeline.setFixedHeight(114)                   # график без лишнего места снизу
        self.timeline.zoom_requested.connect(lambda d: self.change_zoom(ZOOM_STEP if d > 0 else 1 / ZOOM_STEP))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.scroll.setObjectName("graphFrame")             # рамка только у графика
        self.scroll.horizontalScrollBar().setSingleStep(10)  # мелкий шаг: прокрутка плавная
        self.scroll.setWidget(self.timeline)
        self.scroll.setFixedHeight(132)                     # график + место под горизонтальную прокрутку
        root.addWidget(self.scroll)
        graph_hint = QLabel("Наведите курсор на элементы графика, чтобы увидеть подробности.")
        theme.tag(graph_hint, "muted")
        root.addWidget(graph_hint)

        root.addWidget(QLabel("<b>Программы за день</b>"))
        self.apps_lbl = QLabel()
        self.apps_lbl.setWordWrap(True)
        root.addWidget(self.apps_lbl)
        root.addStretch()

        self.refresh()

    def resizeEvent(self, event):
        """При изменении размера окна пересчитываем ширину графика."""
        super().resizeEvent(event)
        self.apply_zoom()

    def set_zoom(self, zoom):
        """Ставит масштаб в пределах MIN_ZOOM..MAX_ZOOM."""
        self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        self.apply_zoom()

    def change_zoom(self, factor):
        """Меняет масштаб в несколько раз."""
        self.set_zoom(self.zoom * factor)

    def apply_zoom(self):
        """Задаёт ширину графика по масштабу и ширине окна."""
        view_w = max(self.scroll.viewport().width(), 300)
        self.timeline.setFixedWidth(max(view_w, int(view_w * self.zoom)))
        self.timeline.set_zoom(self.zoom)
        self.zoom_lbl.setText(f"{round(self.zoom * 100)}%")

    def shift(self, n):
        """Сдвигает дату на n дней, но не дальше сегодня."""
        new_day = self.day + timedelta(days=n)
        if new_day > date.today():
            return
        self.show_day(new_day)

    def show_day(self, day):
        """Открывает указанный день."""
        self.day = day
        self.refresh()

    def refresh(self):
        """Читает базу и обновляет экран."""
        if date.today() != self.today:                      # наступил новый день
            if self.day == self.today:                      # был открыт «сегодня»: переходим на новый
                self.day = date.today()
            self.today = date.today()
        start, end = reports.day_bounds(self.day)
        con = storage.connect()
        try:
            summary = reports.day_summary(con, self.day)
            segs = reports.day_segments(con, self.day)
            threshold = reports.threshold_line(con, self.day)
            bars = tasks.day_task_bars(con, start, end)     # полосы задач за день
            bar_stats = [tasks.span_stats(con, s, e) for s, e, _n, _c in bars]  # статистика для подсказок
            heartbeat = float(storage.get_setting(con, "heartbeat", "0") or 0)  # последняя отметка сборщика
        finally:
            con.close()
        self.timeline.set_data(self.day, segs, start, end, bars, bar_stats)
        set_sample(self.nodata_sample, theme.PAPER)         # миниатюра «нет данных» — цвет фона текущей темы
        vp = self.scroll.viewport()                         # область под графиком
        vp_pal = vp.palette()
        vp_pal.setColor(QPalette.ColorRole.Window, QColor(theme.PAPER))  # фон области = фон графика
        vp.setPalette(vp_pal)
        vp.setAutoFillBackground(True)                      # пусть Qt закрашивает фон этим цветом

        title = f"{self.day:%d.%m.%Y}, {WEEKDAYS[self.day.weekday()]}"
        if self.day == date.today():
            title += " (сегодня)"
        self.date_lbl.setText(title)
        self.work_lbl.setText(f"Работа: {reports.fmt_hm(summary['work_sec'])}")
        self.idle_lbl.setText(f"Бездействие: {reports.fmt_hm(summary['idle_sec'])}")
        self.nodata_lbl.setText(f"Нет данных (сон, выключение, пауза): {reports.fmt_hm(summary['nodata_sec'])}")
        self.threshold_lbl.setText(threshold)

        if self.day == date.today() and now_ts() - heartbeat > 120:  # отметки нет больше двух минут
            self.health_lbl.setText(f"Сбор данных остановлен: последняя отметка в {reports.fmt_clock(heartbeat)}. "
                                    "Перезапустите WorkTime.")
        else:
            self.health_lbl.setText("")

        if summary["first"] is None:
            self.span_lbl.setText("В этот день работы не было")
        else:
            self.span_lbl.setText(f"Первая активность в {reports.fmt_clock(summary['first'])}, "
                                  f"последняя в {reports.fmt_clock(summary['last'])}")

        lines = [f"{pretty_name(app)} — {reports.fmt_hm(sec)}"
                 for app, sec in summary["apps"][:10]]
        self.apps_lbl.setText("\n".join(lines) if lines else "Нет данных о программах за этот день.")
        self.next_btn.setEnabled(self.day < date.today())
        self.apply_zoom()
