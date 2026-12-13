"""
ui/tasks_view.py — вкладка «Задачи»: начать, вернуться к недавней, завершить, переименовать,
удалить, цвет и комментарии. Двойной клик по ячейке меняет именно эту ячейку.
Таблицы сортируются по клику на заголовок столбца. Строка определяется по названию задачи или номеру периода,
а не по номеру строки: после сортировки номер строки меняется.
"""

import logging                                              # журнал событий
from datetime import datetime                              # форматирование времени

from PySide6.QtCore import Qt                               # флаги Qt: положение меню, роли данных
from PySide6.QtGui import QColor                            # цвет для ячеек и окна выбора
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox,
                               QPushButton, QTableWidget,
                               QVBoxLayout, QWidget)        # виджеты окна

import actions                                              # удаление задачи с копией
import reports                                              # границы дней и форматирование
import storage                                              # база
import tasks                                                # отметки задач
import theme                                                # цвет подсветки ячейки в выбранной теме
import ui.tooltip_text as tooltip_text                      # экранирование текста подсказок
from ui.color_dialog import pick_task_color                 # окно выбора цвета задачи
from ui.widgets import ResizeGrip                           # ручка для изменения высоты таблицы
from ui.period_dialog import PeriodPicker, preset_buttons  # выбор дат и быстрые периоды
from ui.session_dialog import SessionDialog              # окно правки сессии
from ui.sortable import enable_sorting, id_at as _id_at, set_row  # сортировка таблиц по заголовкам

COL_NAME, COL_COMMENT = 0, 5                                # номера столбцов сводки, по которым есть действия


def fmt_dt(ts):
    """Дата и время для таблиц, например 12.12 10:55."""
    return datetime.fromtimestamp(ts).strftime("%d.%m %H:%M")


class TasksView(QWidget):
    """Вкладка «Задачи»."""

    def __init__(self):
        super().__init__()                                  # инициализация виджета
        self.task_names = []                                # названия задач в сводке, для проверки выбора
        self.task_comments = {}                             # комментарий по названию задачи
        self.task_colors = {}                               # цвета задач
        self.selected_task = None                           # задача, выбранная одним кликом
        self.period_comments = {}                           # комментарий по номеру периода
        self.period_data = {}                               # номер -> (название, начало, конец или None)
        self.selected_pid = None                            # сессия, выбранная в истории
        root = QVBoxLayout(self)                            # главный слой

        self.picker = PeriodPicker()                        # общий период всех вкладок
        self.picker.changed.connect(self.refresh)
        root.addLayout(preset_buttons(self.picker))         # быстрые периоды над полями дат, как во «Сводке»
        root.addWidget(self.picker)

        self.status_lbl = QLabel()                          # что идёт сейчас
        self.status_lbl.setTextFormat(Qt.TextFormat.PlainText)  # название задачи показываем как есть
        theme.tag(self.status_lbl, "accent")                # акцент, как итоги во «Сводке»
        self.stop_btn = QPushButton("Завершить задачу")     # создаём здесь, чтобы положить в строку статуса
        self.stop_btn.clicked.connect(self.stop_task)
        status_row = QHBoxLayout()                          # строка статуса: слева сводка, справа «Завершить»
        status_row.addWidget(self.status_lbl, 1)            # сводка тянется влево
        status_row.addWidget(self.stop_btn)                 # «Завершить» — на одном уровне с сводкой, над «Начать»
        root.addLayout(status_row)

        row = QHBoxLayout()                                 # строка: новая задача и «Начать задачу»
        self.name_edit = QLineEdit()                        # поле названия новой задачи
        self.name_edit.setPlaceholderText("Название новой задачи, например «Отчёт для Ивана»")
        self.name_edit.returnPressed.connect(self.start_task)  # Enter в поле тоже начинает задачу
        self.start_btn = QPushButton("Начать задачу")
        self.start_btn.clicked.connect(self.start_task)
        self.stop_btn.setMinimumWidth(self.start_btn.fontMetrics().horizontalAdvance(self.stop_btn.text()) + 40)
        self.start_btn.setMinimumWidth(self.stop_btn.minimumWidth())  # кнопки одинаковой ширины, стоят друг над другом
        row.addWidget(self.name_edit, 1)
        row.addWidget(self.start_btn)
        root.addLayout(row)

        resume_row = QHBoxLayout()                          # строка: возврат к недавней задаче
        resume_row.addWidget(QLabel("Вернуться к задаче:"))
        self.resume_combo = QComboBox()                     # список недавних задач
        self.resume_combo.setMinimumWidth(420)
        self.resume_btn = QPushButton("Вернуться к выбранной")
        self.resume_btn.clicked.connect(self.resume_task)
        resume_row.addWidget(self.resume_combo, 1)
        resume_row.addWidget(self.resume_btn)
        root.addLayout(resume_row)

        tip = QLabel("Новая задача завершает предыдущую. Чтобы вернуться к любой недавней задаче, "
                     "выберите её в списке и нажмите «Вернуться к выбранной».")
        tip.setWordWrap(True)                               # переносим текст, чтобы окно можно было сжать
        theme.tag(tip, "muted")                             # пояснение — серым, как порог простоя
        root.addWidget(tip)

        root.addWidget(QLabel("<b>Задачи за период</b>"))
        # по умолчанию: самая большая затрата времени сверху, как было раньше
        self.totals_tbl = self._make_table(
            ["Задача", "Работа", "Сессий", "Начало", "Конец", "Комментарий"], sort_col=1, descending=True)
        self.totals_tbl.cellClicked.connect(self.select_task)
        self.totals_tbl.cellDoubleClicked.connect(self.on_summary_double_click)
        self.totals_tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.totals_tbl.customContextMenuRequested.connect(self.summary_menu)
        root.addWidget(self.totals_tbl)
        root.addWidget(ResizeGrip(self.totals_tbl, start_height=260))  # ручка: тянем — таблица выше или ниже

        actions_row = QHBoxLayout()                         # кнопки для выбранной задачи под сводкой
        self.color_btn = QPushButton("Цвет выбранной задачи")
        self.color_btn.clicked.connect(self.pick_color)
        self.delete_btn = QPushButton("Удалить выбранную задачу")
        self.delete_btn.clicked.connect(self.delete_selected)
        for btn in (self.color_btn, self.delete_btn):       # ширина по тексту: текст виден целиком, без растягивания
            btn.setMinimumWidth(btn.fontMetrics().horizontalAdvance(btn.text()) + 40)
            actions_row.addWidget(btn)
        actions_row.addStretch()                            # лишнее место справа, кнопки не тянутся на всё окно
        root.addLayout(actions_row)
        self.selected_lbl = QLabel()                        # какая задача выбрана
        self.selected_lbl.setTextFormat(Qt.TextFormat.PlainText)
        theme.tag(self.selected_lbl, "accent_plain")
        root.addWidget(self.selected_lbl)

        root.addWidget(QLabel("<b>Журнал сессий</b>"))
        length_note = QLabel("«Длительность» — всё время сессии, вместе с бездействием, сном и паузой. "
                             "В «Задачах за период» учитывается только работа.")
        length_note.setWordWrap(True)
        theme.tag(length_note, "muted")
        root.addWidget(length_note)
        # по умолчанию: сессии в порядке начала, как было раньше
        self.periods_tbl = self._make_table(["Начало", "Конец", "Длительность", "Задача", "Комментарий"],
                                            sort_col=0, descending=False)
        self.periods_tbl.cellDoubleClicked.connect(self.edit_period_comment)
        self.periods_tbl.cellClicked.connect(self.select_period)
        self.periods_tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.periods_tbl.customContextMenuRequested.connect(self.period_menu)
        root.addWidget(self.periods_tbl)
        root.addWidget(ResizeGrip(self.periods_tbl, start_height=260))  # ручка: тянем — таблица выше или ниже

        session_row = QHBoxLayout()                         # правка выбранной сессии
        self.edit_session_btn = QPushButton("Изменить выбранную сессию")
        self.edit_session_btn.clicked.connect(lambda: self.edit_period(self.selected_pid))
        self.delete_session_btn = QPushButton("Удалить выбранную сессию")
        self.delete_session_btn.clicked.connect(lambda: self.delete_period(self.selected_pid))
        for btn in (self.edit_session_btn, self.delete_session_btn):
            btn.setMinimumWidth(btn.fontMetrics().horizontalAdvance(btn.text()) + 40)
            session_row.addWidget(btn)
        session_row.addStretch()
        root.addLayout(session_row)

        for text in (                                       # пояснения под таблицами, каждое отдельным абзацем
                "Правый клик по задаче открывает меню. "
                "Двойной клик по названию переименовывает задачу, по комментарию — меняет комментарий. "
                "Полный комментарий видно в подсказке при наведении на него. ",
                "Клик по заголовку столбца сортирует таблицу по нему, повторный клик меняет порядок."):
            hint = QLabel(text)
            hint.setWordWrap(True)
            theme.tag(hint, "muted")
            root.addWidget(hint)

        self.refresh()

    def _make_table(self, headers, sort_col, descending):
        """Таблица только для чтения. Подсвечивается только ячейка под курсором. Сортировка по клику на заголовок."""
        tbl = QTableWidget(0, len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tbl.setMouseTracking(True)                          # нужно для подсветки под курсором
        tbl.horizontalHeader().setStretchLastSection(True)
        enable_sorting(tbl, sort_col, descending)           # клик по заголовку сортирует таблицу
        tbl.setStyleSheet(theme.hover_css())                # подсветка ячейки в текущей теме
        return tbl

    # ---------- действия ----------

    def start_task(self):
        """Начинает новую задачу из поля ввода."""
        try:
            tasks.start(self.name_edit.text())
        except ValueError:
            QMessageBox.warning(self, "WorkTime", "Введите название задачи.")
            return
        self.name_edit.clear()
        self.refresh()

    def resume_task(self):
        """Продолжает задачу, выбранную в списке недавних."""
        name = self.resume_combo.currentData()
        if not name:
            QMessageBox.information(self, "WorkTime", "Выберите задачу в списке.")
            return
        tasks.start(name)
        self.refresh()

    def stop_task(self):
        """Завершает текущую задачу."""
        tasks.stop()
        self.refresh()

    def _select(self, name):
        """Выбирает задачу для цвета и удаления и пишет, какая выбрана."""
        self.selected_task = name
        self.selected_lbl.setText(f"Выбрана задача: «{name}». Цвет и удаление относятся к ней.")

    def select_task(self, row, _col):
        """Один клик по строке сводки выбирает задачу для цвета и удаления."""
        name = _id_at(self.totals_tbl, row)                 # задача в этой строке (строки можно сортировать)
        if name:
            self._select(name)

    def on_summary_double_click(self, row, col):
        """Двойной клик: по названию — переименовать, по комментарию — комментарий."""
        name = _id_at(self.totals_tbl, row)
        if not name:
            return
        if col == COL_NAME:
            self.rename_task(name)
        elif col == COL_COMMENT:
            self.edit_task_comment(name)

    def rename_task(self, old):
        """Окно переименования задачи. Цвет и комментарий сохраняются."""
        new, ok = QInputDialog.getText(self, "Переименовать задачу", "Новое название:", text=old)
        if not ok or not new.strip() or new.strip() == old:
            return
        try:
            tasks.rename_task(old, new)
        except ValueError as exc:
            QMessageBox.warning(self, "WorkTime", str(exc))
            return
        if self.selected_task == old:
            self.selected_task = new.strip()
        self.refresh()

    def edit_task_comment(self, name):
        """Окно комментария к задаче."""
        text, ok = QInputDialog.getMultiLineText(
            self, "Комментарий", f"«{name}»:", self.task_comments.get(name, ""))
        if ok:
            tasks.set_task_comment(name, text)
            self.refresh()

    def delete_task_by_name(self, name):
        """Удаляет задачу после подтверждения. Вместе с ней удаляется её время в сводках."""
        answer = QMessageBox.question(
            self, "Удалить задачу",
            f"Удалить задачу «{name}» вместе со всеми сессиями? Время по ней пропадёт из сводок. "
            "Перед удалением сохранится копия базы: вернуть задачу можно будет через «Восстановить из копии» "
            "в настройках, но всё записанное после удаления тогда пропадёт.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            actions.delete_task(name)
        except Exception:
            logging.getLogger("worktime").exception("Не удалось удалить задачу")
            QMessageBox.warning(self, "WorkTime", "Не удалось удалить задачу. Подробности в журнале событий.")
            return
        if self.selected_task == name:
            self.selected_task = None
        self.refresh()

    def delete_selected(self):
        """Кнопка «Удалить выбранную»."""
        if not self.selected_task:
            QMessageBox.information(self, "WorkTime", "Сначала выберите задачу в «Задачи за период».")
            return
        self.delete_task_by_name(self.selected_task)

    def summary_menu(self, pos):
        """Контекстное меню строки сводки: переименовать, комментарий, цвет, удалить."""
        row = self.totals_tbl.rowAt(pos.y())
        name = _id_at(self.totals_tbl, row)
        if not name:
            return
        self._select(name)
        menu = QMenu(self)
        menu.addAction("Переименовать…", lambda: self.rename_task(name))
        menu.addAction("Комментарий…", lambda: self.edit_task_comment(name))
        menu.addAction("Цвет…", self.pick_color)
        menu.addSeparator()
        menu.addAction("Удалить задачу…", lambda: self.delete_task_by_name(name))
        menu.exec(self.totals_tbl.viewport().mapToGlobal(pos))

    def pick_color(self):
        """Выбор цвета для выбранной задачи."""
        if not self.selected_task or self.selected_task not in self.task_names:
            QMessageBox.information(self, "WorkTime",
                                    "Сначала выберите задачу в «Задачи за период».")
            return
        name = self.selected_task
        current = QColor(self.task_colors.get(name, "#ffffff"))
        color = pick_task_color(self, name, current)
        if color is not None:
            tasks.set_task_color(name, color.name())
            self.refresh()

    def edit_period_comment(self, row, _col):
        """Окно комментария к периоду (двойной клик по любой ячейке строки)."""
        pid = _id_at(self.periods_tbl, row)
        if pid is not None:
            self.comment_period(pid)

    def comment_period(self, pid):
        """Окно комментария к сессии по её номеру."""
        text, ok = QInputDialog.getMultiLineText(
            self, "Комментарий к сессии", "Что делали в эту сессию:", self.period_comments.get(pid, ""))
        if ok:
            tasks.set_period_comment(pid, text)
            self.refresh()

    # ---------- правка сессий ----------

    def select_period(self, row, _col):
        """Один клик по строке истории выбирает сессию."""
        self.selected_pid = _id_at(self.periods_tbl, row)

    def period_menu(self, pos):
        """Контекстное меню сессии."""
        row = self.periods_tbl.rowAt(pos.y())
        pid = _id_at(self.periods_tbl, row)
        if pid is None:
            return
        self.selected_pid = pid
        self.periods_tbl.selectRow(row)
        menu = QMenu(self)
        menu.addAction("Изменить сессию…", lambda: self.edit_period(pid))
        menu.addAction("Комментарий…", lambda: self.comment_period(pid))
        menu.addAction("Удалить сессию…", lambda: self.delete_period(pid))
        menu.exec(self.periods_tbl.viewport().mapToGlobal(pos))

    def edit_period(self, pid):
        """Окно правки: задача, начало и конец сессии."""
        if pid not in self.period_data:
            QMessageBox.information(self, "WorkTime", "Сначала выберите сессию в «Журнале сессий».")
            return
        con = storage.connect()
        try:
            names = tasks.task_names(con)
        finally:
            con.close()
        dlg = SessionDialog(self, names, *self.period_data[pid])
        while dlg.exec():                                   # при ошибке окно остаётся открытым
            try:
                tasks.update_period(pid, *dlg.values())
            except ValueError as exc:
                QMessageBox.warning(self, "WorkTime", str(exc))
                continue
            break
        self.refresh()

    def delete_period(self, pid):
        """Удаляет одну сессию после подтверждения."""
        if pid not in self.period_data:
            QMessageBox.information(self, "WorkTime", "Сначала выберите сессию в «Журнале сессий».")
            return
        name, start_at, _end = self.period_data[pid]
        answer = QMessageBox.question(
            self, "Удалить сессию",
            f"Удалить сессию задачи «{name}» от {fmt_dt(start_at)}? Это нельзя отменить.")
        if answer == QMessageBox.StandardButton.Yes:
            tasks.delete_period(pid)
            self.selected_pid = None
            self.refresh()

    # ---------- отображение ----------

    def fill_resume_list(self, recent, act):
        """Список недавних задач. Текущая задача в список не попадает. Выбор сохраняется."""
        keep = self.resume_combo.currentData()
        self.resume_combo.clear()
        for name, last_t in recent:
            if act and name == act[1]:
                continue
            self.resume_combo.addItem(f"{name}  —  последний раз: {fmt_dt(last_t)}", name)
        idx = self.resume_combo.findData(keep)
        if idx >= 0:
            self.resume_combo.setCurrentIndex(idx)

    def refresh(self):
        """Перечитывает базу и заполняет таблицы и список за выбранный период."""
        self.picker.roll_over()
        d1, d2 = self.picker.dates()
        con = storage.connect()
        try:
            act = tasks.active(con)
            recent = tasks.recent_tasks(con)
            if d2 >= d1:
                a = reports.day_bounds(d1)[0]
                b = reports.day_bounds(d2)[1]
                summary = tasks.task_summary(con, a, b)
                per = tasks.periods(con, a, b)
            else:
                summary, per = [], []
            self.task_colors = tasks.task_colors(con)
        finally:
            con.close()

        self.stop_btn.setVisible(bool(act))                 # «Завершить» показываем только при запущенной задаче
        if act:
            self.status_lbl.setText(f"Сейчас: «{act[1]}», с {fmt_dt(act[2])}")
        else:
            if not recent:                                  # задач ещё не было
                self.status_lbl.setText("Задач пока нет. Введите название сверху и нажмите «Начать задачу».")
            else:
                self.status_lbl.setText("Сейчас ни одна задача не запущена")
        self.fill_resume_list(recent, act)

        self.task_names = [item["name"] for item in summary]
        self.task_comments = {item["name"]: item["comment"] for item in summary}
        self.period_comments = {p[0]: p[4] for p in per}
        self.period_data = {p[0]: (p[1], p[2], None if act and act[0] == p[0] else p[3]) for p in per}

        # пока таблицу заполняем, сортировку выключаем: иначе строки переставляются при каждой вставке
        self.totals_tbl.setSortingEnabled(False)
        self.totals_tbl.setRowCount(len(summary))
        for r, item in enumerate(summary):
            self._set_row(self.totals_tbl, r,
                          [item["name"], reports.fmt_hm(item["work"]), item["sessions"],
                           fmt_dt(item["first"]), fmt_dt(item["last"]), item["comment"]],
                          [item["name"].casefold(), item["work"], item["sessions"],
                           item["first"], item["last"], item["comment"].casefold()],
                          ident=item["name"])
            cell = self.totals_tbl.item(r, COL_NAME)
            cell.setBackground(QColor(self.task_colors.get(item["name"], "#ffffff")))
            cell.setForeground(QColor("#1d1d1d"))           # текст на цветном фоне всегда тёмный
            if item["comment"]:                             # длинный комментарий обрезается в ячейке: полный текст в подсказке
                self.totals_tbl.item(r, COL_COMMENT).setToolTip(tooltip_text.escape(item["comment"]))
        self.totals_tbl.setSortingEnabled(True)             # сортировка по выбранному столбцу

        if self.selected_task not in self.task_names:
            self.selected_task = None
            self.selected_lbl.setText("Задача не выбрана. Один клик по строке в «Задачи за период» выбирает её.")

        self.periods_tbl.setSortingEnabled(False)
        self.periods_tbl.setRowCount(len(per))
        for r, (pid, name, s, e, comment) in enumerate(per):
            is_active = bool(act) and act[0] == pid
            end_text = "сейчас" if is_active else fmt_dt(e)
            self._set_row(self.periods_tbl, r,
                          [fmt_dt(s), end_text, reports.fmt_hm(e - s), name, comment],
                          [s, e, e - s, name.casefold(), comment.casefold()],
                          ident=pid)
            task_cell = self.periods_tbl.item(r, 3)         # ячейка «Задача» в журнале сессий
            task_cell.setBackground(QColor(self.task_colors.get(name, "#ffffff")))  # тот же цвет, что в «Задачах за период»
            task_cell.setForeground(QColor("#1d1d1d"))      # текст на цветном фоне всегда тёмный
            if comment:                                     # полный комментарий сессии в подсказке
                self.periods_tbl.item(r, 4).setToolTip(tooltip_text.escape(comment))
        self.periods_tbl.setSortingEnabled(True)
        self.periods_tbl.clearSelection()                   # после перечитывания строки могли сдвинуться
        for r in range(self.periods_tbl.rowCount()):
            if _id_at(self.periods_tbl, r) == self.selected_pid:
                self.periods_tbl.selectRow(r)
        theme.fit_table(self.totals_tbl, left=(0, 5))       # задача и комментарий — слева
        theme.fit_table(self.periods_tbl, left=(3, 4))      # задача и комментарий — слева

    def _set_row(self, tbl, row, texts, keys, ident=None):
        """Заполняет строку: texts — что видно, keys — по чему сортировать, ident — название задачи или номер периода."""
        set_row(tbl, row, texts, keys, ident)
