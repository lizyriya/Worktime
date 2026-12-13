"""
ui/calendar_view.py — История: календарь месяца. В ячейке число, часы работы и полоса задач дня.
Столбец справа — итог недели. Клик по ячейке открывает экран дня.
"""
import theme                                                # стили подписей и кнопок

import calendar                                             # сетка месяца
from datetime import date, timedelta                        # даты и сдвиги

from PySide6.QtCore import Qt, Signal                       # флаги и сигнал «выбран день»
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)  # виджеты

import reports                                              # часы по дням, недели, форматирование
import storage                                              # база
import tasks                                                # полосы задач
from ui.widgets import DayStrip                             # мини-график дня с полосами задач

MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
          "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
WEEKDAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


class CalendarView(QWidget):
    """Календарь месяца."""

    day_chosen = Signal(date)                               # сигнал: пользователь выбрал дату

    def __init__(self):
        super().__init__()
        today = date.today()
        self.year, self.month = today.year, today.month
        self.today = today                                  # чтобы заметить начало нового месяца
        self.grid_host = None                               # виджет сетки; пересоздаётся при обновлении

        self.root = QVBoxLayout(self)
        nav = QHBoxLayout()
        self.prev_btn = QPushButton("←")
        self.prev_btn.setFixedWidth(40)
        self.title = QLabel()
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme.tag(self.title, "subheading")
        self.next_btn = QPushButton("→")
        self.next_btn.setFixedWidth(40)
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.title, 1)
        nav.addWidget(self.next_btn)
        self.prev_btn.clicked.connect(lambda: self.shift(-1))
        self.next_btn.clicked.connect(lambda: self.shift(1))
        self.root.addLayout(nav)

        self.refresh()

    def shift(self, n):
        """Сдвигает месяц на n шагов с переходом через год."""
        m = self.month + n
        self.year += (m - 1) // 12
        self.month = (m - 1) % 12 + 1
        self.refresh()

    def refresh(self):
        """Пересоздаёт сетку месяца и заполняет её данными из базы."""
        now = date.today()
        if now != self.today:
            if (self.year, self.month) == (self.today.year, self.today.month):
                self.year, self.month = now.year, now.month  # был открыт текущий месяц
            self.today = now
        if self.grid_host is not None:
            self.root.removeWidget(self.grid_host)
            self.grid_host.deleteLater()
        self.grid_host = QWidget()
        grid = QGridLayout(self.grid_host)
        grid.setSpacing(12)                         # одинаковый зазор между всеми ячейками по горизонтали и вертикали

        for col, name in enumerate(WEEKDAYS_SHORT + ["Неделя"]):
            lbl = QLabel(name)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(lbl, 0, col)

        weeks = calendar.monthcalendar(self.year, self.month)
        first_day = date(self.year, self.month, 1)
        next_first = date(self.year + (self.month == 12), self.month % 12 + 1, 1)
        con = storage.connect()
        try:
            hours = reports.hours_by_day(con, self.year, self.month)
            month_bars = tasks.day_task_bars(con, reports.day_bounds(first_day)[0],
                                             reports.day_bounds(next_first)[0])
            week_totals = []
            for week in weeks:
                first_num = next(n for n in week if n)
                d0 = date(self.year, self.month, first_num)
                monday = d0 - timedelta(days=d0.weekday())
                week_totals.append(reports.week_stats(con, monday))
        finally:
            con.close()

        total = sum(hours.values())
        workdays = len(hours)
        title = f"{MONTHS[self.month - 1]} {self.year} · итого {reports.fmt_hm(total)}"
        if workdays:
            title += f" · рабочих дней {workdays} · в среднем {reports.fmt_hm(total / workdays)}"
        self.title.setText(title)

        today = date.today()
        for row, (week, wtotal) in enumerate(zip(weeks, week_totals), start=1):
            for col, num in enumerate(week):
                if num == 0:
                    continue
                d = date(self.year, self.month, num)
                secs = hours.get(d)
                text = f"{num}\n{reports.fmt_hm(secs)}" if secs else str(num)
                cell = QWidget()                            # ячейка: кнопка дня и полоса задач под ней
                cell_lay = QVBoxLayout(cell)
                cell_lay.setContentsMargins(0, 0, 0, 0)
                cell_lay.setSpacing(4)              # небольшой зазор между квадратиком дня и полоской задач
                btn = QPushButton(text)
                btn.setMinimumHeight(56)                    # не ниже этого, но растягивается по высоте окна
                btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)  # ячейка дня заполняет место
                style = theme.day_button_css(bool(secs))    # день с работой выделен фоном
                if d == today:
                    style += "font-weight:700;"             # сегодняшний день выделен жирным, без рамки
                btn.setStyleSheet(style)
                btn.clicked.connect(lambda checked=False, day=d: self.day_chosen.emit(day))
                strip = DayStrip(height=6)                  # полоса задач этого дня
                a, b = reports.day_bounds(d)
                day_bars = [(max(s, a), min(e, b), n, c) for s, e, n, c in month_bars if s < b and e > a]
                strip.set_bars(d, day_bars)
                cell_lay.addWidget(btn)
                cell_lay.addWidget(strip)
                grid.addWidget(cell, row, col)

            wsecs, wdays = wtotal                           # итог недели и число рабочих дней
            if wsecs and wdays:                             # есть работа: итог и средний день
                wtext = f"{reports.fmt_hm(wsecs)}\nв среднем {reports.fmt_hm(wsecs / wdays)} в день"
            elif wsecs:                                     # работа есть, но в один день
                wtext = reports.fmt_hm(wsecs)
            else:                                           # работы не было
                wtext = "—"
            wlbl = QLabel(wtext)
            wlbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            theme.tag(wlbl, "accent_bold")
            grid.addWidget(wlbl, row, 7)
            grid.setRowStretch(row, 1)                  # строка недели растягивается вместе с окном

        self.grid_host.setLayout(grid)
        self.root.addWidget(self.grid_host, 1)              # сетка занимает всё свободное место под заголовком
