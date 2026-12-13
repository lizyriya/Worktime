"""
ui/sortable.py — общие правила сортировки таблиц: клик по заголовку столбца сортирует строки.

Ячейка сортирует не по тексту, а по своему ключу: «9 мин» стоит перед «1 ч 02 мин», даты идут по времени.
В первом столбце можно хранить идентификатор строки (название задачи или номер периода): после сортировки
номер строки меняется, а идентификатор едет вместе со строкой, поэтому по нему и находим данные.
"""

from PySide6.QtCore import Qt                               # флаги Qt: порядок сортировки, роли данных
from PySide6.QtWidgets import QTableWidgetItem              # ячейка таблицы

ID_ROLE = int(Qt.ItemDataRole.UserRole)                     # в первом столбце: идентификатор строки
SORT_ROLE = ID_ROLE + 1                                     # ключ сортировки: число, момент времени или текст


class SortItem(QTableWidgetItem):
    """Ячейка, которая сортирует по своему ключу, а не по тексту."""

    def __lt__(self, other):
        mine, theirs = self.data(SORT_ROLE), other.data(SORT_ROLE)  # ключи обеих ячеек
        if mine is None or theirs is None:                  # ключа нет: сортируем по тексту
            return super().__lt__(other)
        return mine < theirs


def enable_sorting(tbl, sort_col, descending=False):
    """Включает сортировку по клику на заголовок. sort_col — столбец по умолчанию, descending — порядок по умолчанию."""
    order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
    tbl.horizontalHeader().setSortIndicator(sort_col, order)  # Qt сортирует по этому столбцу при включении
    tbl.setSortingEnabled(True)


def set_row(tbl, row, texts, keys, ident=None):
    """Заполняет строку: texts — что видно, keys — по чему сортировать, ident — идентификатор строки (в первом столбце)."""
    for col, (text, key) in enumerate(zip(texts, keys)):
        item = SortItem(str(text))
        item.setData(SORT_ROLE, key)                        # ключ сортировки
        if col == 0 and ident is not None:
            item.setData(ID_ROLE, ident)                    # идентификатор строки
        tbl.setItem(row, col, item)


def id_at(tbl, row):
    """Идентификатор строки row или None. Работает и после сортировки."""
    if row < 0 or row >= tbl.rowCount():
        return None
    item = tbl.item(row, 0)
    return item.data(ID_ROLE) if item is not None else None
