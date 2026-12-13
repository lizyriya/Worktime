"""
main.py — точка входа. Сборщик в фоне, значок в трее, главное окно.
Все действия программы (копии, экспорт, журнал, удаление, автозапуск) находятся в окне настроек.
Запуск с аргументом --tray открывает программу только в трее.
"""

import faulthandler                                         # дамп стеков всех потоков в журнал
from pathlib import Path                                    # путь к файлу значка
import logging                                              # журнал событий
import sys                                                  # аргументы командной строки и выход
import threading                                            # фоновые потоки
import time                                                 # текущее время

from PySide6.QtCore import (QLibraryInfo, QLocale, QObject, Qt, QTimer, QTranslator,
                            Signal)                         # перевод Qt, базовый класс, таймеры
from PySide6.QtGui import QAction, QIcon                    # пункты меню и значок
from PySide6.QtNetwork import QLocalServer, QLocalSocket    # связь между экземплярами программы
from PySide6.QtWidgets import (QApplication, QMenu, QMessageBox,
                               QStyle, QSystemTrayIcon)     # окна, меню, трей

import actions                                              # действия с данными и файлами
import autostart                                            # ярлык автозапуска
import guard                                                # сторож: перезапуск после аварийного завершения
import applog                                               # журнал событий
import storage                                              # база данных
import tasks                                                # забытая задача
import theme                                                # тёмная и светлая тема
from collector import Collector                             # сборщик
from ui.main_window import MainWindow                       # главное окно
from ui.settings_dialog import SettingsDialog, ask_quit    # окно настроек и подтверждение выхода
from version import __version__                             # номер версии

log = logging.getLogger("worktime")                         # журнал программы
DECLINED_KEY = "cleanup_declined"                           # настройка: отказ от удаления старых данных
CLEAN_KEY = "clean_exit"                                    # настройка: "0" пока работаем, "1" после штатного выхода
SERVER_NAME = "WorkTimeSingleInstance"                      # имя канала для связи экземпляров
BACKUP_CHECK_MS = 60 * 60 * 1000                            # проверять автокопию раз в час
WATCH_EVERY = 30                                            # сторожевой таймер проверяет сборщик раз в 30 секунд
STALL_SEC = 120                                             # сборщик не отмечался дольше этого — считаем зависшим


class Notifier(QObject):
    """Передаёт уведомления из фонового потока в главный, где их можно показать в трее."""

    message = Signal(str, str)                              # сигнал: заголовок и текст

    def __init__(self, tray):
        super().__init__()                                  # инициализация объекта Qt
        self.tray = tray                                    # значок, из которого показываем уведомление
        self.message.connect(self.show_message)             # обработчик живёт в главном потоке

    def show_message(self, title, text):
        """Показывает уведомление в трее."""
        self.tray.showMessage(title, text)                  # системное уведомление Windows


def show_window(window):
    """Показывает окно поверх остальных и делает его активным."""
    window.show()                                           # показываем окно
    window.raise_()                                         # поднимаем поверх других окон
    window.activateWindow()                                 # делаем активным


def read_setting(key, default=None):
    """Читает одну настройку из базы. Ошибка базы не должна мешать запуску."""
    con = storage.connect()                                 # своё соединение с базой
    try:
        return storage.get_setting(con, key, default)       # значение или значение по умолчанию
    finally:
        con.close()                                         # базу закрываем всегда


def write_setting(key, value):
    """Записывает одну настройку в базу."""
    con = storage.connect()                                 # своё соединение с базой
    try:
        storage.set_setting(con, key, value)                # сохраняем значение
    finally:
        con.close()                                         # базу закрываем всегда


def dump_threads():
    """Записывает стеки всех потоков в журнал. Нужна, чтобы понять, где зависла программа."""
    handlers = [h for h in log.handlers if hasattr(h, "stream")]  # файловые обработчики журнала
    if not handlers:                                        # журнала нет
        return                                              # дампить некуда
    stream = handlers[0].stream                             # файл журнала
    stream.flush()                                          # сначала дописываем буфер Python
    stream.write("--- стеки потоков ---\n")                  # заголовок дампа
    stream.flush()
    faulthandler.dump_traceback(file=stream, all_threads=True)  # стеки пишем напрямую в файл
    stream.flush()


def another_instance_running():
    """Проверяет, запущена ли уже программа. Если да, отправляет ей команду «открыть окно»."""
    sock = QLocalSocket()                                   # клиентский сокет
    sock.connectToServer(SERVER_NAME)                       # пробуем подключиться к первому экземпляру
    if sock.waitForConnected(500):                          # подключились: программа уже работает
        sock.write(b"show")                                 # отправляем команду
        sock.waitForBytesWritten(500)                       # ждём отправки
        sock.disconnectFromServer()                         # закрываем соединение
        return True                                         # копия уже есть
    return False                                            # это первый экземпляр


def check_database():
    """Проверяет базу перед запуском. Если она повреждена, предлагает восстановить последнюю копию."""
    ok, text = storage.integrity_ok()                       # штатная проверка SQLite
    if ok:                                                  # база в порядке
        return True                                         # продолжаем запуск
    log.error("Проверка базы не пройдена: %s", text)        # причина в журнал
    backup = storage.latest_backup()                        # есть ли копия
    box = QMessageBox(None)                                 # окно без родителя
    box.setWindowTitle("WorkTime: база повреждена")         # заголовок окна
    if backup is None:                                      # копий нет
        box.setText("База данных повреждена, а резервных копий нет. Программа закроется. "
                    "Повреждённый файл остаётся в папке данных.")
        box.exec()                                          # показываем и ждём OK
        return False                                        # запуск не продолжаем
    box.setText(f"База данных повреждена. Восстановить данные из копии от {time.strftime('%d.%m.%Y %H:%M', time.localtime(backup.stat().st_mtime))}?\n\n"
                "Повреждённый файл сохранится рядом, с расширением .broken. "
                "Записи, сделанные после этой копии, будут потеряны.")
    restore_btn = box.addButton("Восстановить", QMessageBox.ButtonRole.AcceptRole)  # кнопка восстановления
    box.addButton("Закрыть программу", QMessageBox.ButtonRole.RejectRole)           # кнопка выхода
    box.exec()                                              # показываем и ждём ответа
    if box.clickedButton() is not restore_btn:              # восстановление не выбрано
        return False                                        # запуск не продолжаем
    storage.restore_from(backup)                            # откладываем повреждённую базу и копируем копию
    log.warning("База восстановлена из копии %s", backup.name)  # записываем в журнал
    return True                                             # продолжаем запуск


def ask_cleanup():
    """Если есть данные старше года, спрашивает, удалить ли их. Отказ запоминается навсегда."""
    con = storage.connect()                                 # база для проверки и записи настройки
    try:
        if storage.get_setting(con, DECLINED_KEY) == "1":   # пользователь уже отказался
            return                                          # больше не спрашиваем
        oldest = storage.oldest_start(con)                  # самое раннее время в базе
        if oldest is None:                                  # база пустая
            return                                          # спрашивать не о чем
        cutoff = time.time() - actions.RETENTION_SEC        # граница: всё раньше старше года
        if oldest >= cutoff:                                # самые старые данные моложе года
            return                                          # спрашивать не о чем

        box = QMessageBox(None)                             # окно без родителя, чтобы показывалось из трея
        box.setWindowTitle("WorkTime: старые данные")       # заголовок окна
        box.setText("В базе есть данные старше года. Удалить их? Перед удалением создаётся копия базы "
                    "в папке backups; вернуть удалённое можно только из неё.")  # вопрос
        delete_btn = box.addButton("Удалить данные старше года",
                                   QMessageBox.ButtonRole.AcceptRole)  # кнопка «удалить»
        keep_btn = box.addButton("Не удалять, больше не спрашивать",
                                 QMessageBox.ButtonRole.RejectRole)    # кнопка «оставить»
        box.exec()                                          # показываем и ждём ответа
        if box.clickedButton() is delete_btn:               # выбрали удаление
            try:
                actions.delete_older_than_year()            # удаляем старше года (после копии)
                log.info("Удалены данные старше года")      # записываем в журнал
            except Exception:                               # копия не создалась: данные не тронуты
                log.exception("Не удалось удалить старые данные")
                QMessageBox.warning(None, "WorkTime", "Не удалось создать копию базы, поэтому данные не удалены.")
        elif box.clickedButton() is keep_btn:               # выбрали «не удалять»
            storage.set_setting(con, DECLINED_KEY, "1")     # запоминаем отказ навсегда
    finally:
        con.close()                                         # базу закрываем всегда


def ask_long_break():
    """Если задача шла во время долгого перерыва, спрашивает, что с ним делать."""
    con = storage.connect()
    try:
        found = tasks.long_break(con)
        if found is None:
            return
        pid, name, left_at, back_at = found
        mark = f"{pid}:{int(back_at)}"
        if storage.get_setting(con, "break_asked") == mark:  # про этот перерыв уже спрашивали
            return
        storage.set_setting(con, "break_asked", mark)
    finally:
        con.close()
    left = time.strftime("%d.%m %H:%M", time.localtime(left_at))
    back = time.strftime("%d.%m %H:%M", time.localtime(back_at))
    box = QMessageBox(None)
    box.setWindowTitle("WorkTime: долгий перерыв")
    box.setTextFormat(Qt.TextFormat.PlainText)              # название задачи показываем как есть
    box.setText(f"Задача «{name}» шла, пока вас не было: с {left} до {back}.\n\nЧто сделать?")
    cut_btn = box.addButton("Убрать перерыв и продолжить", QMessageBox.ButtonRole.AcceptRole)
    stop_btn = box.addButton("Завершить на момент ухода", QMessageBox.ButtonRole.DestructiveRole)
    keep_btn = box.addButton("Оставить как есть", QMessageBox.ButtonRole.RejectRole)
    box.setEscapeButton(keep_btn)
    box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    box.exec()
    if box.clickedButton() is cut_btn:
        tasks.close_at_break(pid, left_at, back_at)
    elif box.clickedButton() is stop_btn:
        tasks.close_at_break(pid, left_at)


def start_watchdog(collector, notifier, started):
    """Сторожевой таймер: если сборщик перестал отмечаться, пишет стеки в журнал и показывает уведомление."""
    def watch():
        """Работает в отдельном потоке и проверяет отметку сборщика."""
        strikes = 0                                         # сколько проверок подряд сборщик молчал
        alerted = False                                     # уже сообщили о зависании
        while collector.running:                            # пока программа работает
            time.sleep(WATCH_EVERY)                         # ждём до следующей проверки
            last = max(getattr(collector, "last_heartbeat", 0.0), started)  # последняя отметка
            if time.time() - last <= STALL_SEC:             # сборщик отмечается
                strikes = 0                                 # сбрасываем счётчик
                if alerted:                                 # до этого было зависание
                    log.info("Сборщик снова работает")      # записываем восстановление
                    alerted = False
                continue
            strikes += 1                                    # молчит ещё раз
            if strikes >= 2 and not alerted:                # две проверки подряд — не случайность (например, сон)
                alerted = True                              # второй раз не сообщаем
                log.critical("Сбор данных не отвечает уже %s с, возможно, он завис", STALL_SEC)
                try:
                    dump_threads()                          # стеки потоков в журнал
                except Exception:                           # дамп не должен ронять сторож
                    log.exception("Не удалось записать стеки потоков")
                notifier.message.emit("WorkTime: сбор данных",
                                      "Сбор данных не отвечает. Подробности в журнале событий.")
    threading.Thread(target=watch, name="watchdog", daemon=True).start()  # запускаем сторожа


WELCOME_TEXT = (                                            # текст приветствия при первом запуске
    "WorkTime сам отслеживает, на что уходит ваше время, и показывает это по дням и задачам.\n\n"
    "Что записывается: какая программа активна, сколько вы работаете, сколько времени вы не нажимаете "
    "клавиши и не двигаете мышь (бездействие), и когда компьютер спал или был выключен. "
    "Всё хранится только на этом компьютере.\n\n"
    "Закрытие окна не останавливает учёт: программа остаётся в трее.\n\n"
    "Чтобы начать задачу, введите её название на вкладке «Задачи» и нажмите «Начать задачу». "
    "Сессия идёт, пока вы не нажмёте «Завершить задачу» или не начнёте другую. По задачам считается только "
    "работа за компьютером, а после перерыва от часа WorkTime спросит, что с ним сделать.\n\n"
    "Подробнее — в «Настройках», раздел «Как считается время»."
)


def app_icon(app):
    """Значок программы. Если есть файл assets\\worktime.ico, берём его; иначе стандартный значок Windows."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))  # папка проекта или временная папка exe
    path = base / "assets" / "worktime.ico"                 # где лежит свой значок
    if path.exists():                                       # свой значок найден
        return QIcon(str(path))                             # используем его
    return app.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)  # запасной вариант


def check_autostart():
    """Проверяет ярлык автозапуска в фоне: PowerShell работает заметно долго, окно ждать не должно."""
    try:
        result = autostart.ensure_current()                 # состояние и, если нужно, исправление
        log.info("Автозапуск: %s", result)                  # результат в журнал
    except Exception:
        log.exception("Не удалось проверить автозапуск")    # ошибка проверки не мешает программе


def main():
    """Собирает всё вместе и запускает цикл приложения."""
    if "--selfcheck" in sys.argv:                           # проверка сборки: импорты работают, программа открывается
        sys.exit(0)                                         # все модули уже загружены при запуске файла
    if "--guard" in sys.argv:                               # этот экземпляр — сторож, окна не нужны
        guard.run(int(sys.argv[sys.argv.index("--guard") + 1]))
        return
    app = QApplication(sys.argv)                            # создаём приложение Qt
    translator = QTranslator()                              # русский перевод стандартных окон Qt
    if translator.load(QLocale(QLocale.Language.Russian), "qtbase", "_",
                       QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)                   # кнопки, календарь и окна Qt станут русскими
    app.setQuitOnLastWindowClosed(False)                    # закрытие окна не завершает программу
    applog.setup()                                          # включаем журнал событий

    def on_thread_error(args):
        """Ошибка в фоновом потоке: пишем в журнал, программа продолжает работать."""
        name = args.thread.name if args.thread is not None else "неизвестный"  # имя потока
        log.critical("Поток %s упал", name,
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))  # с полным стеком
    threading.excepthook = on_thread_error                  # подменяем обработчик ошибок потоков

    from_autostart = "--tray" in sys.argv                   # запуск при входе в Windows
    log.info("Запуск программы, версия %s%s", __version__, " (из автозапуска)" if from_autostart else "")

    if another_instance_running():                          # программа уже работает
        log.info("Уже запущена другая копия, открываю её окно")
        sys.exit(0)                                         # второй экземпляр завершается

    if not check_database():                                # проверка базы перед сбором данных
        log.info("Запуск остановлен: база недоступна")      # в журнал
        sys.exit(1)                                         # выходим с кодом ошибки

    if read_setting(CLEAN_KEY) == "0":                      # прошлый раз не дошли до штатного выхода
        log.warning("Прошлый запуск завершился без корректного завершения (выключение, сбой или закрытие процесса)")
    write_setting(CLEAN_KEY, "0")                           # пока работаем, отмечаем «0»
    try:
        guard.ensure_running()                              # сторож перезапустит программу после аварии
    except Exception:
        log.exception("Не удалось запустить сторожа")       # без сторожа программа работает как раньше

    def apply_theme():
        """Применяет тему из настроек. Вызывается при запуске и после сохранения настроек."""
        dark = read_setting("theme", "light") == "dark"     # выбрана ли тёмная тема
        theme.apply(app, dark)                              # меняем палитру и стиль

    apply_theme()                                           # тема до создания окон

    icon = app_icon(app)                                    # значок программы: свой файл или стандартный
    app.setWindowIcon(icon)                                 # иконка для всех окон

    window = MainWindow()                                   # главное окно
    window.setWindowIcon(icon)                              # иконка окна

    server = QLocalServer()                                 # сервер для команд от других экземпляров
    QLocalServer.removeServer(SERVER_NAME)                  # удаляем старый канал после аварийного выхода
    server.listen(SERVER_NAME)                              # начинаем слушать канал

    def on_second_launch():
        """Пришла команда от второго запуска: открываем окно."""
        conn = server.nextPendingConnection()               # принимаем подключение
        if conn is not None:                                # подключение есть
            conn.disconnectFromServer()                     # закрываем: нужен только факт подключения
            conn.deleteLater()                              # Qt удалит сокет позже
        show_window(window)                                 # показываем окно первого экземпляра
        tray.showMessage("WorkTime уже запущен",            # сообщение видно, даже если программа без консоли
                         "Открыто окно прежней копии. Чтобы запустить новую версию, закройте старую: "
                         "значок в трее → «Выход из WorkTime».")
    server.newConnection.connect(on_second_launch)          # при подключении вызываем обработчик

    tray = QSystemTrayIcon(icon)                            # значок в трее
    tray.setToolTip("WorkTime — учёт рабочего времени")     # подсказка при наведении
    notifier = Notifier(tray)                               # уведомления из фонового потока

    collector = Collector()                                 # сборщик создаём только в первом экземпляре

    def report_error(text):
        """Показывает уведомление о сбое сборщика, если это разрешено в настройках. Вызывается из фонового потока."""
        if read_setting("notify_errors", "1") == "1":       # разрешены ли уведомления
            notifier.message.emit("WorkTime: сбор данных", text)  # передаём в главный поток

    collector.on_error = report_error                       # сообщаем о сбоях через эту функцию
    worker = threading.Thread(target=collector.run, name="collector", daemon=True)  # поток сборщика
    worker.start()                                          # запускаем сбор данных
    start_watchdog(collector, notifier, time.time())        # сторож следит за сборщиком
    threading.Thread(target=check_autostart, name="autostart", daemon=True).start()  # ярлык автозапуска
    log.info("Сборщик запущен")                             # в журнал

    def quit_app():
        """Корректно завершает программу: сборщик дописывает открытый отрезок, потом выход."""
        log.info("Выход из программы")                      # в журнал
        collector.running = False                           # сборщик закончит текущий шаг и выйдет
        worker.join(timeout=5)                              # ждём сборщик не дольше 5 секунд
        write_setting(CLEAN_KEY, "1")                       # отмечаем штатный выход
        server.close()                                      # закрываем канал связи
        tray.hide()                                         # убираем значок из трея
        app.quit()                                          # завершаем приложение

    def open_settings():
        """Открывает окно настроек. Если сохранили, применяем тему и перерисовываем сводку."""
        dlg = SettingsDialog(quit_callback=quit_app)        # окно настроек
        if dlg.exec():                                      # нажали «Сохранить»
            log.info("Настройки сохранены")                 # в журнал
            apply_theme()                                   # тема могла измениться
            window.refresh_all()                            # обновляем экраны с новыми значениями

    def run_auto_backup():
        """Автокопия: вызывается при запуске и раз в час. Показывает уведомление, если копия была сделана."""
        path = actions.auto_backup_if_due()                 # делаем копию, если пора
        if path is not None:                                # копия создана
            log.info("Автокопия: %s", path.name)            # в журнал
            tray.showMessage("WorkTime", f"Автоматическая копия сохранена: {path.name}")

    def on_tray_activated(reason):
        """Клик по значку открывает окно."""
        if reason == QSystemTrayIcon.ActivationReason.Trigger:  # одиночный клик
            show_window(window)                             # показываем окно

    menu = QMenu()                                          # контекстное меню значка
    open_act = QAction("Открыть", menu)                     # пункт «Открыть»
    settings_act = QAction("Настройки…", menu)              # пункт «Настройки»
    pause_act = QAction("Пауза учёта", menu)                # пункт «Пауза учёта»
    quit_act = QAction("Выход из WorkTime", menu)           # пункт «Выход»
    menu.addAction(open_act)                                # открыть окно
    menu.addAction(settings_act)                            # открыть настройки
    menu.addAction(pause_act)                               # пауза учёта
    menu.addSeparator()                                     # разделитель перед выходом
    menu.addAction(quit_act)                                # выход
    tray.setContextMenu(menu)                               # назначаем меню значку

    open_act.triggered.connect(lambda: show_window(window)) # «Открыть» показывает окно
    settings_act.triggered.connect(lambda: open_settings()) # «Настройки» открывают окно настроек
    quit_act.triggered.connect(lambda: quit_app() if ask_quit(None) else None)  # «Выход» после подтверждения
    def toggle_pause():
        """Пауза из меню трея: отрезки не пишутся, время попадает в «Нет данных»."""
        collector.paused = not collector.paused             # переключаем паузу
        pause_act.setText("Продолжить учёт" if collector.paused else "Пауза учёта")
        tray.setToolTip("WorkTime — учёт на паузе" if collector.paused else "WorkTime — учёт рабочего времени")
        window.set_paused(collector.paused)                 # строка о паузе в окне
        log.info("Учёт приостановлен" if collector.paused else "Учёт возобновлён")
    pause_act.triggered.connect(toggle_pause)               # пункт меню переключает паузу
    window.resume_requested.connect(toggle_pause)           # кнопка в строке о паузе
    window.settings_requested.connect(lambda: open_settings())  # кнопка в окне открывает те же настройки
    tray.activated.connect(on_tray_activated)               # клик по значку
    tray.show()                                             # показываем значок

    if "--tray" not in sys.argv or not QSystemTrayIcon.isSystemTrayAvailable():
        show_window(window)                                 # при ручном запуске или без трея показываем окно

    def show_welcome():
        """Показывает приветствие один раз, при первом запуске."""
        if read_setting("welcome_shown", "0") == "1":       # уже показывали
            return
        write_setting("welcome_shown", "1")                 # запоминаем, чтобы больше не показывать
        QMessageBox.information(window, "Добро пожаловать в WorkTime", WELCOME_TEXT)

    asking = []                                             # пока вопрос открыт, второй не показываем

    def check_break():
        if asking:
            return
        asking.append(True)
        try:
            ask_long_break()
            window.refresh_all()
        except Exception:
            log.exception("Не удалось проверить долгий перерыв")
        finally:
            asking.clear()

    break_timer = QTimer()
    break_timer.timeout.connect(check_break)
    break_timer.start(30_000)

    QTimer.singleShot(1500, show_welcome)                   # приветствие через полторы секунды
    QTimer.singleShot(3000, ask_cleanup)                    # вопрос о старых данных через 3 секунды
    QTimer.singleShot(5000, run_auto_backup)                # автокопия через 5 секунд после запуска
    backup_timer = QTimer()                                 # таймер проверки автокопии
    backup_timer.timeout.connect(run_auto_backup)           # раз в час проверяем, пора ли копировать
    backup_timer.start(BACKUP_CHECK_MS)                     # запускаем таймер

    sys.exit(app.exec())                                    # запускаем цикл событий


if __name__ == "__main__":
    main()                                                  # точка входа
