"""
ui/sessions_view.py — вкладка «Сессии задач»: всего над задачей, работа, простой и нет данных.
"""
import theme                                                # стиль подписей

from datetime import datetime                              # форматирование времени

from PySide6.QtGui import QColor                            # цвет фона названий
from PySide6.QtWidgets import (QAbstractItemView, QLabel, QTableWidget,
                               QVBoxLayout, QWidget)        # виджеты

import reports                                              # границы дней и форматирование времени
import storage                                              # база
import tasks                                                # разбивка по задачам
from ui.period_dialog import PeriodPicker, preset_buttons  # выбор дат и быстрые периоды
from ui.sortable import enable_sorting, set_row             # сортировка таблицы по заголовкам

HEADERS = ["Задача", "Длительность", "Работа", "Бездействие", "Нет данных",
           "Сессий", "Начало", "Конец"]    # заголовки таблицы


def fmt_dt(ts):
    """Дата и время, например 12.12 10:55."""
    return datetime.fromtimestamp(ts).strftime("%d.%m %H:%M")  # день.месяц часы:минуты


class SessionsView(QWidget):
    """Вкладка «Сессии задач»."""

    def __init__(self):
        super().__init__()                                  # инициализация виджета
        root = QVBoxLayout(self)                            # главный слой

        self.picker = PeriodPicker()                        # общий период всех вкладок
        self.picker.changed.connect(self.refresh)           # при смене дат обновляем
        root.addLayout(preset_buttons(self.picker))         # быстрые периоды над полями дат, как во «Сводке»
        root.addWidget(self.picker)

        self.totals_lbl = QLabel()                          # итоги за период
        theme.tag(self.totals_lbl, "accent")
        root.addWidget(self.totals_lbl)
        note = QLabel("Длительность = работа + бездействие + нет данных. "
                      "Сессия задачи — от её запуска до завершения.")
        note.setWordWrap(True)                              # переносим текст, чтобы окно можно было сжать
        theme.tag(note, "muted")                            # пояснение — серым, как порог простоя
        root.addWidget(note)                                # пояснение на экране

        self.table = QTableWidget(0, len(HEADERS))          # таблица сессий
        self.table.setHorizontalHeaderLabels(HEADERS)       # заголовки
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)  # только чтение
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)  # строка целиком
        self.table.horizontalHeader().setStretchLastSection(True)  # последний столбец растягивается
        enable_sorting(self.table, sort_col=1, descending=True)  # по умолчанию — самая большая затрата времени сверху
        root.addWidget(self.table)
        sort_hint = QLabel("Клик по заголовку столбца сортирует таблицу по нему, повторный клик меняет порядок.")
        sort_hint.setWordWrap(True)
        theme.tag(sort_hint, "muted")
        root.addWidget(sort_hint)

        self.refresh()                                      # первая загрузка

    def refresh(self):
        """Пересчитывает разбивку по задачам за выбранный период."""
        self.picker.roll_over()
        d1, d2 = self.picker.dates()                        # границы периода
        if d2 < d1:                                         # даты перепутаны
            self.totals_lbl.setText("Дата «по» раньше даты «с»")
            self.table.setRowCount(0)                       # таблицу очищаем
            return
        a = reports.day_bounds(d1)[0]                       # начало первого дня
        b = reports.day_bounds(d2)[1]                       # конец последнего дня
        con = storage.connect()                             # база для чтения
        try:
            rows = tasks.task_breakdown(con, a, b)          # разбивка по задачам
            colors = tasks.task_colors(con)                 # цвета задач
        finally:
            con.close()                                     # базу закрываем всегда

        total = sum(r["total"] for r in rows)               # всего над задачами
        work = sum(r["work"] for r in rows)                 # работа
        idle = sum(r["idle"] for r in rows)                 # простой
        nodata = sum(r["nodata"] for r in rows)             # нет данных
        self.totals_lbl.setText(f"Длительность: {reports.fmt_hm(total)}   ·   "
                                f"Работа: {reports.fmt_hm(work)}   ·   "
                                f"Бездействие: {reports.fmt_hm(idle)}   ·   "
                                f"Нет данных: {reports.fmt_hm(nodata)}")
    
        # пока таблицу заполняем, сортировку выключаем: иначе строки переставляются при каждой вставке
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))                   # строк столько же, сколько задач
        for r, item in enumerate(rows):                     # заполняем таблицу
            texts = [
                item["name"],                               # название задачи
                reports.fmt_hm(item["total"]),              # всего над задачей
                reports.fmt_hm(item["work"]),               # работа
                reports.fmt_hm(item["idle"]),               # простой
                reports.fmt_hm(item["nodata"]),             # нет данных
                item["sessions"],                           # число сессий
                fmt_dt(item["first"]),                      # первый старт
                fmt_dt(item["last"]),                       # последний конец
            ]
            keys = [                                        # по чему сортировать: числа и моменты, а не текст
                item["name"].casefold(), item["total"], item["work"], item["idle"], item["nodata"],
                item["sessions"], item["first"], item["last"],
            ]
            set_row(self.table, r, texts, keys)
            self.table.item(r, 0).setBackground(QColor(colors.get(item["name"], "#ffffff")))  # цвет задачи
        self.table.setSortingEnabled(True)                  # сортировка по выбранному столбцу
        theme.fit_table(self.table, left=(0,))              # название задачи — слева