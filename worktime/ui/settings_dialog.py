"""
ui/settings_dialog.py — окно настроек: учёт, резервные копии, данные, программа и версия.
Копия, экспорт, удаление и открытие папок выполняются сразу.
Порог, уведомления, автокопия, автозапуск и тема сохраняются по кнопке «Сохранить».
"""
import theme                                                # стиль подписей

from datetime import date, datetime
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
                               QPushButton, QSpinBox, QVBoxLayout)

import logging                                              # журнал событий
import actions                                              # действия с данными и файлами
import autostart                                            # автозапуск при входе в Windows
import storage                                              # база для настроек
from ui.period_dialog import ask_export_period              # выбор периода для экспорта
from version import __version__                             # номер версии программы

log = logging.getLogger("worktime")                         # общий журнал программы


HOW_TEXT = (                                                # объяснение, как программа считает время
    "Работа — были нажатия клавиш или движения мыши, и активна программа (окно в фокусе).\n"
    "Бездействие — клавиши и мышь не использовались дольше порога. В бездействие засчитывается весь промежуток с последнего действия. Блокировка экрана считается бездействием.\n"
    "Нет данных — компьютер спал или был выключен, учёт стоял на паузе, либо WorkTime не был запущен.\n"
    "Звонок или просмотр видео без клавиатуры и мыши тоже считаются бездействием.\n"
    "Задачи — в «Задачах за период», «Сводке» и CSV учитывается только работа. Если во время задачи был перерыв "
    "от часа, после возвращения WorkTime спросит, что с ним сделать.\n"
    "Все данные хранятся только на этом компьютере."
)


def ask_quit(parent):
    """Спрашивает подтверждение выхода. Возвращает True, если выходим."""
    answer = QMessageBox.question(
        parent, "WorkTime",
        "Выйти из WorkTime? Учёт остановится, пока программа не будет запущена снова.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
    return answer == QMessageBox.StandardButton.Yes


class SettingsDialog(QDialog):
    """Окно настроек и действий программы."""

    def __init__(self, quit_callback, parent=None):
        super().__init__(parent)
        self.quit_callback = quit_callback                  # функция, которая полностью закрывает программу
        self.setWindowTitle(f"Настройки WorkTime {__version__}")
        self.setMinimumWidth(520)

        con = storage.connect()
        try:
            idle = storage.get_idle_limit(con)
            short = storage.get_short_switch(con)
            notify = storage.get_setting(con, "notify_errors", "1") == "1"
            dark = storage.get_setting(con, "theme", "light") == "dark"
            restart = storage.get_setting(con, "auto_restart", "1") == "1"
        finally:
            con.close()

        root = QVBoxLayout(self)

        # --- Как считается время: короткое объяснение для всех ---
        how_box = QGroupBox("Как считается время")
        how_lay = QVBoxLayout(how_box)
        how_text = QLabel(HOW_TEXT)
        how_text.setWordWrap(True)                          # переносим текст, чтобы окно можно было сжать
        theme.tag(how_text, "muted")
        how_lay.addWidget(how_text)
        root.addWidget(how_box)

        # --- Учёт времени ---
        track_box = QGroupBox("Учёт времени")
        track_form = QFormLayout(track_box)
        self.idle_spin = QSpinBox()
        self.idle_spin.setRange(1, 60)
        self.idle_spin.setSuffix(" мин")
        self.idle_spin.setValue(max(1, idle // 60))
        track_form.addRow("Порог бездействия:", self.idle_spin)
        idle_note = QLabel("Если ввода с клавиатуры и мыши нет дольше порога, весь промежуток "
                           "с последнего ввода считается бездействием. Изменение действует с момента "
                           "сохранения, прошлые данные не меняются.")
        idle_note.setWordWrap(True)
        track_form.addRow(idle_note)
        self.short_spin = QSpinBox()
        self.short_spin.setRange(1, 300)
        self.short_spin.setSuffix(" с")
        self.short_spin.setValue(short)
        track_form.addRow("Считать короткие переключения частью предыдущей программы, если короче:", self.short_spin)
        short_note = QLabel("Если программа была на экране меньше этого времени, это время относится "
                            "к предыдущей программе. Изменение действует на всю историю, "
                            "данные в базе не меняются.")
        short_note.setWordWrap(True)
        track_form.addRow(short_note)
        self.notify_chk = QCheckBox("Показывать уведомление, если сбор данных дал сбой и перезапустился")
        self.notify_chk.setChecked(notify)
        track_form.addRow(self.notify_chk)
        root.addWidget(track_box)

        # --- Резервные копии ---
        backup_box = QGroupBox("Резервные копии")
        backup_lay = QVBoxLayout(backup_box)
        self.auto_chk = QCheckBox("Делать копию автоматически раз в неделю")
        self.auto_chk.setChecked(actions.get_flag("auto_backup", True))
        backup_lay.addWidget(self.auto_chk)
        backup_row = QHBoxLayout()
        now_btn = QPushButton("Сделать копию сейчас")
        now_btn.clicked.connect(self.do_backup)
        folder_btn = QPushButton("Открыть папку копий")
        folder_btn.clicked.connect(self.do_backups_folder)
        backup_row.addWidget(now_btn)
        backup_row.addWidget(folder_btn)
        restore_btn = QPushButton("Восстановить из копии…")
        restore_btn.clicked.connect(self.do_restore)
        backup_row.addWidget(restore_btn)
        backup_row.addStretch()
        backup_lay.addLayout(backup_row)
        backup_note = QLabel("Хранятся 8 последних обычных копий. Копии перед удалением и перед восстановлением "
                             "хранятся отдельно, по 3 последних каждого вида.")
        backup_note.setWordWrap(True)
        theme.tag(backup_note, "muted")
        backup_lay.addWidget(backup_note)
        root.addWidget(backup_box)

        # --- Данные ---
        data_box = QGroupBox("Данные")
        data_lay = QVBoxLayout(data_box)
        data_row = QHBoxLayout()
        export_btn = QPushButton("Экспорт в CSV…")
        export_btn.clicked.connect(self.do_export)
        delete_btn = QPushButton("Удалить данные старше года…")
        delete_btn.clicked.connect(self.do_delete_old)
        data_folder_btn = QPushButton("Открыть папку с данными")
        data_folder_btn.clicked.connect(self.do_data_folder)
        data_row.addWidget(export_btn)
        data_row.addWidget(delete_btn)
        data_row.addWidget(data_folder_btn)
        data_row.addStretch()
        data_lay.addLayout(data_row)
        data_note = QLabel("«Удалить данные старше года» убирает отрезки работы и задачи, начатые больше года назад. "
                           "Задача, которая идёт сейчас, не трогается. Перед удалением создаётся копия базы, "
                           "поэтому удалённое можно вернуть кнопкой «Восстановить из копии».")
        data_note.setWordWrap(True)
        theme.tag(data_note, "muted")
        data_lay.addWidget(data_note)
        root.addWidget(data_box)

        # --- Программа ---
        app_box = QGroupBox("Программа")
        app_lay = QVBoxLayout(app_box)
        self.theme_chk = QCheckBox("Тёмная тема")
        self.theme_chk.setChecked(dark)
        app_lay.addWidget(self.theme_chk)
        self.restart_chk = QCheckBox("Перезапускать WorkTime, если его закрыли не через «Выход из WorkTime»")
        self.restart_chk.setChecked(restart)
        app_lay.addWidget(self.restart_chk)
        self.autostart_chk = QCheckBox("Запускать WorkTime при входе в Windows")
        self.autostart_chk.setChecked(autostart.is_enabled())
        app_lay.addWidget(self.autostart_chk)
        app_row = QHBoxLayout()
        log_btn = QPushButton("Открыть журнал событий")
        log_btn.clicked.connect(self.do_log)
        quit_btn = QPushButton("Выход из WorkTime")
        quit_btn.clicked.connect(self.do_quit)
        app_row.addWidget(log_btn)
        app_row.addWidget(quit_btn)
        app_row.addStretch()
        app_lay.addLayout(app_row)
        root.addWidget(app_box)

        version_lbl = QLabel(f"WorkTime, версия {__version__}")
        theme.tag(version_lbl, "muted")
        root.addWidget(version_lbl)

        buttons = QHBoxLayout()
        cancel_btn = QPushButton("Отмена")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Сохранить")
        save_btn.clicked.connect(self.save)
        buttons.addStretch()
        buttons.addWidget(cancel_btn)
        buttons.addWidget(save_btn)
        root.addLayout(buttons)

    def info(self, text):
        """Короткое сообщение."""
        QMessageBox.information(self, "WorkTime", text)

    def do_backup(self):
        """Копия базы прямо сейчас."""
        try:
            path = actions.backup_now()
        except Exception as exc:
            QMessageBox.warning(self, "WorkTime", "Не удалось сделать копию. Проверьте место на диске и попробуйте снова. Подробности в журнале событий.")
            return
        self.info(f"Копия сохранена: {path.name}")

    def do_backups_folder(self):
        """Открывает папку копий."""
        actions.open_backups_folder()

    def do_restore(self):
        """Спрашивает, из какой копии восстановить данные, и восстанавливает."""
        items = {}
        for path, kind in storage.list_backups():
            when = datetime.fromtimestamp(path.stat().st_mtime).strftime("%d.%m.%Y %H:%M:%S")
            items[f"{when} — {kind}"] = path
        if not items:
            self.info("Копий пока нет.")
            return
        label, ok = QInputDialog.getItem(self, "Восстановить из копии", "Копия:", list(items), 0, False)
        if not ok:
            return
        answer = QMessageBox.question(
            self, "Восстановить из копии",
            f"Заменить все данные и настройки данными из копии «{label}»? Всё записанное позже пропадёт "
            "из программы. Нынешнее состояние сначала сохранится отдельной копией.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            actions.restore_backup(items[label])
        except Exception:
            log.exception("Не удалось восстановить данные из копии")
            QMessageBox.warning(self, "WorkTime", "Не удалось восстановить данные. Подробности в журнале событий.")
            return
        log.warning("Данные восстановлены из копии %s", items[label].name)
        self.info("Данные восстановлены.")
        self.accept()                                       # закрываем окно: программа перечитает тему и экраны

    def do_export(self):
        """Спрашивает период и место файла, затем экспортирует историю в CSV."""
        period = ask_export_period(self)
        if period is None:
            return
        d_from, d_to = period
        label = f"{d_from}-{d_to}" if d_from else "вся-история"
        path, _ = QFileDialog.getSaveFileName(
            self, "Экспорт в CSV", str(Path.home() / f"worktime-{label}.csv"), "CSV (*.csv)")
        if not path:
            return
        try:
            count = actions.export_to(path, d_from, d_to)
        except Exception as exc:
            QMessageBox.warning(self, "WorkTime", "Не удалось сохранить файл. Проверьте, не открыт ли он в другой программе. Подробности в журнале событий.")
            return
        if count == 0:                                      # данных нет, файл не создан
            self.info("За выбранный период данных нет. Файл не создан.")
            return
        box = QMessageBox(self)                             # окно с путём к сохранённому файлу
        box.setWindowTitle("WorkTime")                      # заголовок окна
        box.setText(f"Файл сохранён: {path}\n\nЗаписано дней: {count}")  # путь и число дней
        open_btn = box.addButton("Открыть папку", QMessageBox.ButtonRole.ActionRole)  # открыть папку с файлом
        box.addButton("Закрыть", QMessageBox.ButtonRole.RejectRole)
        box.exec()                                          # показываем и ждём ответа
        if box.clickedButton() is open_btn:                 # выбрали открытие папки
            actions.open_folder(Path(path).parent)          # показываем папку в проводнике

    def do_delete_old(self):
        """Удаляет данные старше года после подтверждения."""
        answer = QMessageBox.question(self, "WorkTime",
                                      "Удалить все данные старше года? Перед удалением создаётся копия базы "
                                      "в папке backups. Вернуть удалённое можно только из неё.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            actions.delete_older_than_year()
        except Exception:                                   # копия не создалась: данные не тронуты
            log.exception("Не удалось удалить старые данные")
            self.info("Не удалось создать копию базы, поэтому данные не удалены. Подробности в журнале событий.")
            return
        self.info("Данные старше года удалены.")

    def do_data_folder(self):
        """Открывает папку с данными."""
        actions.open_data_folder()

    def do_log(self):
        """Открывает журнал событий или сообщает, что его ещё нет."""
        if not actions.open_log():
            self.info("Журнал ещё не создан: программа не записала ни одного события.")

    def do_quit(self):
        """Полностью закрывает программу после подтверждения."""
        if not ask_quit(self):                              # пользователь передумал
            return
        self.reject()
        self.quit_callback()

    def save(self):
        """Сохраняет настройки: порог, уведомления, тему, автокопию и автозапуск."""
        con = storage.connect()
        try:
            storage.set_idle_limit(con, self.idle_spin.value() * 60)
            storage.set_short_switch(con, self.short_spin.value())
            storage.set_setting(con, "notify_errors", "1" if self.notify_chk.isChecked() else "0")
            storage.set_setting(con, "theme", "dark" if self.theme_chk.isChecked() else "light")
            storage.set_setting(con, "auto_restart", "1" if self.restart_chk.isChecked() else "0")
        finally:
            con.close()
        actions.set_flag("auto_backup", self.auto_chk.isChecked())
        try:
            autostart.set_enabled(self.autostart_chk.isChecked())
        except Exception as exc:
            QMessageBox.warning(self, "WorkTime", "Не удалось изменить автозапуск. Подробности в журнале событий.")
            return
        self.accept()
