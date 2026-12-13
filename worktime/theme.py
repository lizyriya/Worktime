"""
theme.py — светлая и тёмная тема в минималистичном оформлении.
Все цвета, рамки и стили подписей и кнопок задаются здесь. Шрифт — системный (Windows).
Переключение темы работает сразу, без перезапуска: repolish пересобирает все виджеты.
"""

from PySide6.QtCore import Qt                               # выравнивание ячеек
from PySide6.QtWidgets import QAbstractItemView              # режимы прокрутки таблиц
from PySide6.QtGui import QColor, QPalette                  # цвета и палитра Qt
from PySide6.QtWidgets import QLabel                        # подписи с общим стилем

DARK = False                                                # сейчас включена тёмная тема
PAPER = "#ffffff"                                           # фон графика, он же цвет «нет данных»

LIGHT = {                                                   # светлая тема
    "window": "#fafafa", "base": "#ffffff", "alt": "#f4f5f7", "button": "#f1f2f4",
    "ink": "#23272f", "muted": "#7a808c", "accent": "#3f7f7a", "error": "#c0392b",
    "hover": "#eef1f0", "press": "#e3e8e7", "day": "#e3efed", "day_ink": "#23302e",
    "line": "#d9dce1", "placeholder": "#9aa0a8", "selected": "#dfe9e7",
}
DARK_T = {                                                  # тёмная тема
    "window": "#1b1e23", "base": "#22262c", "alt": "#262a31", "button": "#262a31",
    "ink": "#e4e7ec", "muted": "#8d94a0", "accent": "#6fb8b2", "error": "#e06c5b",
    "hover": "#2c3239", "press": "#343a42", "day": "#23403d", "day_ink": "#e4e7ec",
    "line": "#343a43", "placeholder": "#7b828e", "selected": "#2b3d3b",
}


def _t():
    """Палитра текущей темы."""
    return DARK_T if DARK else LIGHT


def palette_line():
    """Цвет тонкой границы миниатюр и линий в текущей теме."""
    return _t()["line"]


def ink():
    """Основной цвет текста в текущей теме: для строгих элементов, например ручек ползунков."""
    return _t()["ink"]


def muted_color():
    """Второстепенный цвет текста: подписи часов на графике, пояснения, порог простоя."""
    return _t()["muted"]


def accent():
    """Акцентный цвет в текущей теме: для заголовков, итогов и текущего времени."""
    return _t()["accent"]


def apply(app, dark):
    """Применяет тему ко всему приложению."""
    global DARK, PAPER                                      # меняем общие значения модуля
    DARK = bool(dark)                                       # запоминаем выбор
    PAPER = DARK_T["base"] if DARK else LIGHT["base"]       # фон графика в выбранной теме
    t = _t()
    app.setStyle("Fusion")                                  # один стиль для обеих тем
    pal = QPalette()                                        # палитра с нуля
    roles = {
        QPalette.ColorRole.Window: t["window"],
        QPalette.ColorRole.WindowText: t["ink"],
        QPalette.ColorRole.Base: t["base"],
        QPalette.ColorRole.AlternateBase: t["alt"],
        QPalette.ColorRole.ToolTipBase: t["base"],
        QPalette.ColorRole.ToolTipText: t["ink"],
        QPalette.ColorRole.Text: t["ink"],
        QPalette.ColorRole.Button: t["button"],
        QPalette.ColorRole.ButtonText: t["ink"],
        QPalette.ColorRole.Highlight: t["accent"],
        QPalette.ColorRole.HighlightedText: "#ffffff" if not DARK else "#11151a",
        QPalette.ColorRole.PlaceholderText: t["placeholder"],
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    app.setPalette(pal)                                     # палитра для всех окон
    app.setStyleSheet(app_css())                            # минималистичные кнопки, вкладки, таблицы
    repolish(app)                                           # пересобираем виджеты, которые держат свои стили


def app_css():
    """Общий стиль приложения: плоские кнопки без рамок, вкладки с подчёркиванием, таблицы без сетки."""
    t = _t()
    return f"""
        QPushButton {{ border: none; border-radius: 6px; padding: 6px 14px;
                      background: {t['button']}; color: {t['ink']}; }}
        QPushButton:hover {{ background: {t['hover']}; }}
        QPushButton:pressed {{ background: {t['press']}; }}
        QPushButton:disabled {{ color: {t['muted']}; }}
        QTabWidget::pane {{ border: none; }}
        QTabBar::tab {{ background: transparent; color: {t['muted']}; padding: 8px 14px; border: none; }}
        QTabBar::tab:selected {{ color: {t['ink']}; border-bottom: 2px solid {t['accent']}; }}
        QTabBar::tab:hover {{ color: {t['ink']}; }}
        QTableWidget {{ background: {t['base']}; border: 1px solid {t['line']}; gridline-color: {t['line']}; }}
        QHeaderView {{ background: {t['base']}; border: none; }}
        QHeaderView::section {{ background: {t['base']}; color: {t['ink']}; border: none;
                               border-right: 1px solid {t['line']}; border-bottom: 1px solid {t['line']};
                               padding: 6px 10px; font-weight: 600; }}
        QTableCornerButton::section {{ background: {t['base']}; border: none;
                                      border-right: 1px solid {t['line']}; border-bottom: 1px solid {t['line']}; }}
        QScrollArea {{ border: none; }}
        QScrollBar:vertical {{ background: {t['base']}; border: 1px solid {t['line']}; width: 12px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {t['line']}; border-radius: 3px; min-height: 30px; margin: 2px; }}
        QScrollBar::handle:vertical:hover {{ background: {t['muted']}; }}
        QScrollBar::handle:vertical:disabled {{ background: transparent; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        QScrollBar#pageScroll:vertical {{ background: transparent; border: none; }}
        QScrollBar#pageScroll::handle:vertical {{ background: {t['line']}; }}
        QScrollBar#pageScroll::handle:vertical:disabled {{ background: transparent; }}
        QScrollBar:horizontal {{ background: {t['base']}; border: 1px solid {t['line']}; height: 12px; margin: 0; }}
        QScrollBar::handle:horizontal {{ background: {t['line']}; border-radius: 3px; min-width: 30px; margin: 2px; }}
        QScrollBar::handle:horizontal:hover {{ background: {t['muted']}; }}
        QScrollBar::handle:horizontal:disabled {{ background: transparent; }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
        QScrollArea#graphFrame {{ border: 1px solid {t['line']}; }}
        QGroupBox {{ border: none; margin-top: 14px; font-weight: 600; }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 0px; padding: 0px; color: {t['ink']}; }}
        QToolTip {{ background: {t['base']}; color: {t['ink']}; border: 1px solid {t['line']};
                   padding: 8px 12px; }}
    """


def palette_css(kind):
    """Стиль подписи по её виду. Один набор видов на всё приложение, цвета зависят от темы."""
    t = _t()
    styles = {
        "title": f"font-size:22px; font-weight:600; color:{t['accent']};",     # крупная строка работы
        "heading": f"font-size:16px; font-weight:600; color:{t['ink']};",      # дата дня
        "subheading": f"font-size:15px; font-weight:600; color:{t['ink']};",   # заголовки разделов
        "accent": f"font-size:16px; font-weight:600; color:{t['accent']};",    # итоги в сводках
        "accent_bold": f"color:{t['accent']}; font-weight:600;",               # итоги недели
        "accent_plain": f"color:{t['accent']};",                               # выбранная задача
        "muted": f"color:{t['muted']};",                                       # подсказки и версия
        "framed": f"color:{t['muted']};",                                      # порог простоя: без рамки
        "error": f"color:{t['error']}; font-weight:600;",                      # предупреждение о сборе
    }
    return styles.get(kind, "")


def tag(label, kind):
    """Назначает подписи вид из palette_css. При смене темы стиль пересоздаётся автоматически."""
    label.setProperty("css", kind)                          # запоминаем вид подписи
    label.setStyleSheet(palette_css(kind))                  # применяем стиль текущей темы


def day_button_css(has_work):
    """Стиль кнопки дня в календаре: день с работой отмечен мягким фоном без рамки."""
    if not has_work:
        return ""                                           # обычная кнопка без стиля
    t = _t()
    return f"background:{t['day']}; color:{t['day_ink']}; border:none;"


def repolish(app):
    """Перестраивает все виджеты в новой палитре. Виджеты со своим стилем иначе сохраняют цвета из момента создания."""
    hover = hover_css()                                     # подсветка таблиц в текущей теме
    for w in app.allWidgets():                              # все окна и элементы программы
        if isinstance(w, QLabel) and w.property("css"):      # подпись с общим видом
            w.setStyleSheet(palette_css(w.property("css")))  # пересчитываем её цвет под тему
        if "QTableWidget::item:hover" in w.styleSheet():    # таблица с подсветкой ячейки
            w.setStyleSheet(hover)                          # пересоздаём подсветку под текущую тему
        w.style().unpolish(w)                               # сбрасываем закэшированные цвета виджета
        w.style().polish(w)                                 # заново применяем палитру и стили
        w.update()                                          # перерисовываем


def fit_table(tbl, left=()):
    """Оформляет таблицу после заполнения.
    Все столбцы, кроме последнего, по содержимому с запасом. Последний столбец растягивается
    на оставшуюся ширину окна и не раздувается по самому длинному тексту: он обрезается с «…».
    Значения центрируются, столбцы из left (текст) выравниваются по левому краю."""
    last = tbl.columnCount() - 1
    tbl.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)    # плавная прокрутка без скачков
    tbl.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    tbl.resizeColumnsToContents()                           # сначала по самому длинному значению
    for col in range(last):
        tbl.setColumnWidth(col, tbl.columnWidth(col) + 24)  # запас справа от каждого значения
    tbl.setColumnWidth(last, 120)                           # стартовая ширина, дальше растягивается
    tbl.horizontalHeader().setStretchLastSection(True)      # последний столбец занимает остаток окна
    for row in range(tbl.rowCount()):                       # выравнивание ячеек
        for col in range(tbl.columnCount()):
            item = tbl.item(row, col)
            if item is not None:
                h = Qt.AlignmentFlag.AlignLeft if col in left else Qt.AlignmentFlag.AlignHCenter
                item.setTextAlignment(h | Qt.AlignmentFlag.AlignVCenter)


def hover_css():
    """Стиль подсветки ячейки под курсором для таблиц."""
    return f"QTableWidget::item:hover {{ background: {_t()['hover']}; }}"  # подсветка только одной ячейки
