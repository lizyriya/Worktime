"""
ui/summary_view.py — вкладка «Сводка»: время по программам и задачам за период.
Над таблицей — полосы долей: программы и задачи. Наведите курсор на кусок, чтобы увидеть долю.
"""

from html import escape                                     # названия не должны читаться как разметка

from PySide6.QtWidgets import (QAbstractItemView, QLabel,
                               QTableWidget, QVBoxLayout, QWidget)

import reports                                              # сводка за период, форматирование
import storage                                              # база
import tasks                                                # сводка по задачам
import theme                                                # подсветка строк в выбранной теме
from app_names import pretty_name                           # понятные названия программ
from ui.period_dialog import PeriodPicker, preset_buttons
from ui.sortable import enable_sorting, set_row             # сортировка таблицы по заголовкам
from ui.widgets import COLORS, StripBar                     # полосы долей и палитра программ


class SummaryView(QWidget):
    """Вкладка «Программы»."""

    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)

        self.picker = PeriodPicker()                        # общий период всех вкладок
        self.picker.changed.connect(self.refresh)
        root.addLayout(preset_buttons(self.picker))         # быстрые периоды над полями дат
        root.addWidget(self.picker)

        self.totals_lbl = QLabel()
        theme.tag(self.totals_lbl, "accent")
        root.addWidget(self.totals_lbl)

        root.addWidget(QLabel("<b>Программы</b> — доля времени работы"))
        self.apps_bar = StripBar(height=20)
        root.addWidget(self.apps_bar)
        self.apps_legend = QLabel()
        self.apps_legend.setWordWrap(True)
        root.addWidget(self.apps_legend)

        root.addWidget(QLabel("<b>Задачи</b> — доля времени работы"))
        self.tasks_bar = StripBar(height=20)
        root.addWidget(self.tasks_bar)
        self.tasks_legend = QLabel()
        self.tasks_legend.setWordWrap(True)
        root.addWidget(self.tasks_legend)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Программа", "Время", "Доля"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMouseTracking(True)
        self.table.setStyleSheet(theme.hover_css())
        self.table.horizontalHeader().setStretchLastSection(True)
        enable_sorting(self.table, sort_col=1, descending=True)  # по умолчанию — самая большая затрата времени сверху
        root.addWidget(self.table)
        short_note = QLabel("Программы короче минуты не показаны, но их время учитывается в итогах.")
        theme.tag(short_note, "muted")                      # пояснение серым
        root.addWidget(short_note)
        sort_hint = QLabel("Клик по заголовку столбца сортирует таблицу по нему, повторный клик меняет порядок.")
        sort_hint.setWordWrap(True)
        theme.tag(sort_hint, "muted")
        root.addWidget(sort_hint)

        self.refresh()

    def _legend(self, items):
        """Текст пояснения под полосой: название и процент."""
        total = sum(s for s, _c, _n in items)
        if total <= 0:
            return "Нет данных за период"
        parts = [f"<span style='color:{c}'>■</span> {escape(n)} {s / total * 100:.0f}%" for s, c, n in items]
        return "  ".join(parts)

    def refresh(self):
        """Пересчитывает сводку за выбранный период."""
        self.picker.roll_over()
        d1, d2 = self.picker.dates()
        if d2 < d1:
            self.totals_lbl.setText("Дата «по» раньше даты «с»")
            self.table.setRowCount(0)
            self.apps_bar.set_items([])
            self.tasks_bar.set_items([])
            return
        con = storage.connect()
        try:
            s = reports.period_summary(con, d1, d2)
            a, b = reports.day_bounds(d1)[0], reports.day_bounds(d2)[1]
            task_rows = tasks.task_summary(con, a, b)
            task_colors = tasks.task_colors(con)
        finally:
            con.close()
        total = s["work_sec"]
        self.totals_lbl.setText(f"Работа: {reports.fmt_hm(total)}   ·   "
                                f"Бездействие: {reports.fmt_hm(s['idle_sec'])}   ·   "
                                f"Нет данных: {reports.fmt_hm(s['nodata_sec'])}")

        app_items = [(sec, COLORS[i % len(COLORS)], pretty_name(app))
                     for i, (app, sec) in enumerate(s["apps"])]
        self.apps_bar.set_items(app_items)
        self.apps_legend.setText(self._legend(app_items))

        task_items = [(t["work"], task_colors.get(t["name"], "#ffffff"), t["name"]) for t in task_rows]
        covered = sum(t["work"] for t in task_rows)         # работа, которая пришлась на задачи
        unselected = total - covered                        # работа, когда задача не была выбрана
        if unselected > 0.5:                                # меньше полсекунды не показываем
            task_items.append((unselected, theme.PAPER, "Задача не была выбрана"))  # белый кусок (фон графика) в конце
        self.tasks_bar.set_items(task_items)
        self.tasks_legend.setText(self._legend(task_items) if task_items else "Задач за период не было")

        # пока таблицу заполняем, сортировку выключаем: иначе строки переставляются при каждой вставке
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(s["apps"]))
        for row, (app, sec) in enumerate(s["apps"]):
            share_text = f"{sec / total * 100:.0f}%" if total else "—"
            share_key = sec / total if total else 0.0       # доля как число, чтобы сортировать по ней
            set_row(self.table, row,
                    [pretty_name(app), reports.fmt_hm(sec), share_text],
                    [pretty_name(app).casefold(), sec, share_key])
        self.table.setSortingEnabled(True)                  # сортировка по выбранному столбцу
        theme.fit_table(self.table, left=(0,))              # название программы — слева
