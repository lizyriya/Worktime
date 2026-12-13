"""
ui/session_dialog.py — окно правки одной сессии задачи: задача, начало и конец.
"""
from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import (QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox,
                               QFormLayout, QLabel)


def _edit(ts):
    """Поле даты и времени со значением ts."""
    edit = QDateTimeEdit(QDateTime.fromSecsSinceEpoch(int(ts)))
    edit.setCalendarPopup(True)
    edit.setDisplayFormat("dd.MM.yyyy HH:mm")
    return edit


def _value(edit, initial, original):
    """Новое значение поля. Если поле не трогали, возвращает прежнее время вместе с долями секунды."""
    if edit.dateTime() == initial:
        return original
    secs = edit.dateTime().toSecsSinceEpoch()
    return float(secs - secs % 60)                          # в поле видны только минуты


class SessionDialog(QDialog):
    """Правка сессии. end_at=None: сессия ещё идёт, конец не меняется."""

    def __init__(self, parent, names, name, start_at, end_at):
        super().__init__(parent)
        self.setWindowTitle("Изменить сессию")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        self.name_box = QComboBox()                         # можно выбрать задачу или вписать новую
        self.name_box.setEditable(True)
        self.name_box.addItems(names)
        self.name_box.setCurrentText(name)
        form.addRow("Задача:", self.name_box)
        self.start_at, self.end_at = start_at, end_at
        self.start_edit = _edit(start_at)
        self.start_initial = self.start_edit.dateTime()
        form.addRow("Начало:", self.start_edit)
        self.end_edit = None
        if end_at is None:
            form.addRow("Конец:", QLabel("сессия ещё идёт"))
        else:
            self.end_edit = _edit(end_at)
            self.end_initial = self.end_edit.dateTime()
            form.addRow("Конец:", self.end_edit)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        """(название, начало, конец) для tasks.update_period."""
        start_at = _value(self.start_edit, self.start_initial, self.start_at)
        end_at = None
        if self.end_edit is not None:
            end_at = _value(self.end_edit, self.end_initial, self.end_at)
        return self.name_box.currentText(), start_at, end_at
