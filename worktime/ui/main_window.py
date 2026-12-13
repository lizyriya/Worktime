"""
ui/main_window.py — главное окно: вкладки «День», «История», «Программы», «Задачи», «Сессии задач»
и кнопка настроек. Закрытие окна только прячет его: сборщик продолжает работать.
"""

from PySide6.QtCore import Qt, QTimer, Signal               # таймер, сигнал, флаги
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QTabWidget,
                               QVBoxLayout, QWidget)      # виджеты

import theme                                                # стиль подписей

from ui.calendar_view import CalendarView                   # история
from ui.day_view import DayView                             # экран дня
from ui.sessions_view import SessionsView                   # сессии задач
from ui.summary_view import SummaryView                     # сводка по программам
from ui.tasks_view import TasksView                         # задачи

REFRESH_MS = 30_000                                         # обновлять данные каждые 30 секунд


def scrollable(view):
    """Оборачивает вкладку в прокрутку: если окно ниже содержимого, появляется полоса прокрутки,
    а окно можно уменьшать по высоте. Без этого минимальная высота окна зависит от текста."""
    area = QScrollArea()
    area.setWidgetResizable(True)                           # содержимое по ширине окна
    area.setFrameShape(QFrame.Shape.NoFrame)                # без рамки вокруг вкладки
    area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)  # место под полосу всегда занято: содержимое не прыгает
    area.verticalScrollBar().setObjectName("pageScroll")    # полоса без фона и рамки, видна только при сжатии окна
    area.setWidget(view)
    return area


class MainWindow(QWidget):
    """Окно программы с вкладками."""

    settings_requested = Signal()                           # сигнал: нажали «Настройки»
    resume_requested = Signal()                             # сигнал: нажали «Продолжить учёт»

    def __init__(self):
        super().__init__()                                  # инициализация окна
        self.setWindowTitle("WorkTime")                     # заголовок окна
        self.resize(1000, 740)                              # стартовый размер

        self.tabs = QTabWidget()                            # контейнер вкладок
        self.settings_btn = QPushButton("Настройки")        # кнопка в углу
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        self.tabs.setCornerWidget(self.settings_btn)        # ставим в правый верхний угол

        self.day_view = DayView()                           # вкладка «День»
        self.calendar_view = CalendarView()                 # вкладка «История»
        self.summary_view = SummaryView()                   # вкладка «Программы»
        self.tasks_view = TasksView()                       # вкладка «Задачи»
        self.sessions_view = SessionsView()                 # вкладка «Сессии задач»
        self.day_page = scrollable(self.day_view)           # каждая вкладка прокручивается
        self.tabs.addTab(self.day_page, "День")
        self.tabs.addTab(scrollable(self.tasks_view), "Задачи")
        self.tabs.addTab(scrollable(self.summary_view), "Сводка")
        self.tabs.addTab(scrollable(self.sessions_view), "Сессии задач")
        self.tabs.addTab(scrollable(self.calendar_view), "История")
        self.calendar_view.day_chosen.connect(self.open_day)  # клик по дню открывает экран дня
        self.tabs.currentChanged.connect(lambda _index: self.refresh_all())  # при переходе данные свежие

        layout = QVBoxLayout(self)                          # главный слой
        self.pause_bar = QWidget()                          # заметная строка, пока учёт на паузе
        pause_row = QHBoxLayout(self.pause_bar)
        pause_row.setContentsMargins(0, 0, 0, 0)
        pause_lbl = QLabel("Учёт на паузе: время сейчас не записывается.")
        theme.tag(pause_lbl, "error")
        resume_btn = QPushButton("Продолжить учёт")
        resume_btn.clicked.connect(self.resume_requested.emit)
        pause_row.addWidget(pause_lbl)
        pause_row.addWidget(resume_btn)
        pause_row.addStretch()
        self.pause_bar.setVisible(False)
        layout.addWidget(self.pause_bar)
        layout.addWidget(self.tabs)                         # вкладки занимают окно

        self.timer = QTimer(self)                           # таймер обновления
        self.timer.timeout.connect(self.refresh_all)
        self.timer.start(REFRESH_MS)                        # запускаем

    def set_paused(self, paused):
        """Показывает или прячет строку о паузе."""
        self.pause_bar.setVisible(paused)

    def open_day(self, day):
        """Открывает экран дня за выбранную дату."""
        self.day_view.show_day(day)                         # показываем день
        self.tabs.setCurrentWidget(self.day_page)           # переходим на вкладку

    def refresh_all(self):
        """Обновляет открытую вкладку. Остальные обновятся при переходе на них; спрятанное окно не считаем."""
        if not self.isVisible() or self.isMinimized():
            return
        self.tabs.currentWidget().widget().refresh()        # вкладка лежит внутри прокрутки

    def showEvent(self, event):
        """При каждом открытии окна свежие данные."""
        super().showEvent(event)
        self.refresh_all()

    def closeEvent(self, event):
        """Крестик прячет окно в трей."""
        event.ignore()                                      # отменяем закрытие
        self.hide()                                         # прячем окно