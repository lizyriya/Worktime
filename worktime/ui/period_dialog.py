"""
ui/period_dialog.py — выбор периода дат: поля «с» и «по», быстрые периоды, окно выбора периода для экспорта.
Период общий для вкладок «Сводка», «Задачи» и «Сессии задач»: выбрали в одной — в остальных тоже.
"""
from PySide6.QtWidgets import QPushButton                      # кнопки быстрых периодов
import storage                                              # база для «вся история»

from datetime import date, timedelta                        # даты и сдвиги

from PySide6.QtCore import QDate, Signal                    # даты Qt и сигнал «период изменился»
from PySide6.QtWidgets import (QComboBox, QDateEdit, QDialog, QDialogButtonBox, QMessageBox,
                               QHBoxLayout, QLabel, QVBoxLayout, QWidget)  # виджеты

EXPORT_PRESETS = ["Эта неделя", "Этот месяц", "Этот год", "Вся история", "Свой период"]  # варианты экспорта
PRESETS = [("Сегодня", "today"), ("Эта неделя", "week"), ("Этот месяц", "month"),   # подпись и ключ быстрого периода
           ("Этот год", "year"), ("Вся история", "all")]

_shared = {"key": "today", "dates": None, "today": date.today()}  # общий период: ключ кнопки (или None), даты, день расчёта
_members = []                                               # все поля дат, которые следуют за общим периодом


def _qdate(d):
    """Перевод даты Python в дату Qt."""
    return QDate(d.year, d.month, d.day)                    # год, месяц, день


def period_for(key, today):
    """Даты (с, по) для быстрого периода ключа key на день today."""
    if key == "today":                                      # только сегодня
        return today, today
    if key == "week":                                       # текущая неделя с понедельника
        return today - timedelta(days=today.weekday()), today
    if key == "month":                                      # текущий месяц
        return today.replace(day=1), today
    if key == "year":                                       # текущий год
        return today.replace(month=1, day=1), today
    return _oldest_day(), today                             # вся история


class PeriodPicker(QWidget):
    """Два поля с датами: «с» и «по». Обе даты включаются в период.
    shared=True — поля следуют за общим периодом всех вкладок; shared=False — свой независимый период."""

    changed = Signal()                                      # сигнал: период изменился, вкладка должна обновиться

    def __init__(self, d_from=None, d_to=None, parent=None, shared=True):
        super().__init__(parent)                            # инициализация виджета
        today = date.today()                                # сегодня
        if shared:                                          # общий период
            if _shared["dates"] is None:                    # самый первый запуск: период по умолчанию
                _shared["dates"] = period_for(_shared["key"], today)
            self._state = _shared                           # читаем и пишем общий период
            _members.append(self)                           # запоминаем, чтобы синхронизировать
        else:                                               # свой период
            self._state = {"key": None, "dates": (d_from, d_to), "today": today}
        self._buttons = {}                                  # ключ -> кнопка быстрого периода
        row = QHBoxLayout(self)                             # строка с полями
        row.setContentsMargins(0, 0, 0, 0)                  # без лишних отступов
        self.from_edit = QDateEdit()                        # поле «с»
        self.from_edit.setCalendarPopup(True)               # календарь по нажатию
        self.from_edit.setDisplayFormat("dd.MM.yyyy")       # формат даты
        self.to_edit = QDateEdit()                          # поле «по»
        self.to_edit.setCalendarPopup(True)
        self.to_edit.setDisplayFormat("dd.MM.yyyy")
        row.addWidget(QLabel("с"))
        row.addWidget(self.from_edit)
        row.addWidget(QLabel("по"))
        row.addWidget(self.to_edit)
        row.addStretch()                                    # поля прижимаем влево
        self._show()                                        # ставим даты из периода
        self.from_edit.dateChanged.connect(self._edited)    # при смене даты сообщаем
        self.to_edit.dateChanged.connect(self._edited)

    def _show(self):
        """Ставит даты периода в поля без лишних сигналов и выделяет жирным выбранную быструю кнопку."""
        d1, d2 = self._state["dates"]
        for edit, value in ((self.from_edit, d1), (self.to_edit, d2)):
            edit.blockSignals(True)                         # обновление уже идёт, повторно не запускаем
            edit.setDate(_qdate(value))
            edit.blockSignals(False)
        self._mark()                                        # выделяем нужную кнопку

    def _mark(self):
        """Выделяет жирным быструю кнопку выбранного периода; у остальных вид обычный."""
        for key, btn in self._buttons.items():
            if self._state["key"] == key:                   # этот период выбран
                btn.setStyleSheet(f"QPushButton {{ font-weight: 700; }}")
            else:                                           # этот период не выбран
                btn.setStyleSheet("")

    def _publish(self):
        """Сообщает всем вкладкам о новом периоде: поля обновляются, каждая вкладка перечитывает данные."""
        for member in (_members if self._state is _shared else [self]):  # общий период или свой
            member._show()                                  # поля и кнопки в нужном виде
            member.changed.emit()                           # вкладка обновляется

    def _edited(self, _date):
        """Дату поменяли вручную: период больше не совпадает с быстрой кнопкой."""
        self._state["key"] = None                           # кнопка больше не выделена
        self._state["dates"] = self.dates()                 # запоминаем новые даты
        self._publish()                                     # остальные вкладки тоже

    def use_preset(self, key):
        """Нажали быструю кнопку: общий период становится этим периодом на сегодня."""
        today = date.today()                                # сегодня
        self._state["key"] = key                            # запоминаем, какую кнопку выделять
        self._state["today"] = today                        # день расчёта
        self._state["dates"] = period_for(key, today)       # даты периода
        self._publish()                                     # все вкладки

    def roll_over(self, today=None):
        """Сдвигает период после полуночи. Вызывается перед чтением данных."""
        today = today or date.today()
        if today == self._state["today"]:                   # день не сменился
            return
        d_from, d_to = self._state["dates"]
        if self._state["key"] is not None:                  # быстрый период — пересчитываем
            d_from, d_to = period_for(self._state["key"], today)
        elif d_to == self._state["today"]:                  # свой период «по сегодня»
            d_to = today
        self._state["today"] = today
        self._state["dates"] = (d_from, d_to)
        for member in (_members if self._state is _shared else [self]):
            member._show()                                  # тихо обновляем поля; вкладка перечитает данные сама

    def dates(self):
        """Возвращает (дата «с», дата «по») как даты Python."""
        return self.from_edit.date().toPython(), self.to_edit.date().toPython()

    def set_dates(self, d_from, d_to):
        """Меняет обе даты разом."""
        self.from_edit.setDate(_qdate(d_from))
        self.to_edit.setDate(_qdate(d_to))


def _oldest_day():
    """Самый ранний день в базе или сегодня, если данных нет."""
    con = storage.connect()                                 # база
    try:
        ts = storage.oldest_start(con)                      # самое раннее время
    finally:
        con.close()                                         # базу закрываем всегда
    return date.fromtimestamp(ts) if ts else date.today()   # день или сегодня


def preset_buttons(picker):
    """Ряд быстрых периодов над полями дат: сегодня, неделя, месяц, год, вся история."""
    row = QHBoxLayout()                                     # строка кнопок
    for text, key in PRESETS:                               # каждая кнопка
        btn = QPushButton(text)                             # кнопка периода
        btn.clicked.connect(lambda _checked=False, k=key: picker.use_preset(k))  # выбираем период
        picker._buttons[key] = btn                          # запоминаем, чтобы выделять
        row.addWidget(btn)
    row.addStretch()                                        # кнопки прижимаем влево
    picker._mark()                                          # выделяем текущий период
    return row


def preset_range(index, today=None):
    """Границы периода для варианта экспорта. Для «Вся история» и «Свой период» возвращает (None, None)."""
    today = today or date.today()                           # сегодня
    if index == 0:                                          # текущая неделя с понедельника
        return today - timedelta(days=today.weekday()), today
    if index == 1:                                          # текущий месяц
        return today.replace(day=1), today
    if index == 2:                                          # текущий год
        return today.replace(month=1, day=1), today
    return None, None                                       # вся история или свой период


def ask_export_period(parent):
    """Окно выбора периода для экспорта. Возвращает (дата «с», дата «по») или (None, None) для всей истории; None — отмена."""
    today = date.today()                                    # сегодня
    dlg = QDialog(parent)                                   # окно выбора
    dlg.setWindowTitle("Экспорт в CSV: за какой период?")   # заголовок окна
    layout = QVBoxLayout(dlg)                               # слой окна
    layout.addWidget(QLabel("Выберите период. В файл попадут только дни, за которые есть данные."))
    combo = QComboBox()                                     # готовые варианты
    combo.addItems(EXPORT_PRESETS)                          # названия вариантов
    layout.addWidget(combo)
    picker = PeriodPicker(today.replace(day=1), today, dlg, shared=False)  # свой период, не общий с вкладками
    layout.addWidget(picker)
    picker.setVisible(False)                                # скрываем, пока не выбран «Свой период»

    def on_change(index):
        """Меняет даты под выбранный вариант и показывает поля только для своего периода."""
        picker.setVisible(index == len(EXPORT_PRESETS) - 1)  # поля видны только для «Свой период»
        a, b = preset_range(index, today)                   # даты варианта
        if a is not None:                                   # для варианта с датами
            picker.set_dates(a, b)                          # показываем их в полях

    combo.currentIndexChanged.connect(on_change)            # при выборе варианта
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dlg.accept)                    # «Ок» закрывает с результатом «принято»
    buttons.rejected.connect(dlg.reject)                    # «Отмена» закрывает без результата
    layout.addWidget(buttons)
    while True:
        if not dlg.exec():                                  # окно закрыто без «Ок»
            return None
        index = combo.currentIndex()                        # выбранный вариант
        if index != len(EXPORT_PRESETS) - 1:                # готовый вариант или вся история
            return preset_range(index, today)
        d_from, d_to = picker.dates()                       # даты из полей «Свой период»
        if d_to < d_from:                                   # даты перепутаны: предупреждаем и оставляем окно
            QMessageBox.warning(dlg, "WorkTime", "Дата «по» раньше даты «с». Исправьте период.")
            continue
        return d_from, d_to
