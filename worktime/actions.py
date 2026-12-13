"""
actions.py — действия с данными и файлами: копии, экспорт, удаление старых данных, открытие папок.
Окон здесь нет: окно настроек и запуск программы вызывают эти функции.
"""

import os                                                   # открытие папок и файлов в Windows
import time                                                 # текущее время для расписания копий

import exporter                                             # экспорт истории в CSV
import storage                                              # база данных
import tasks                                                # периоды задач для очистки старых данных

LAST_BACKUP_KEY = "last_backup"                             # настройка: время последней копии
BACKUP_EVERY_SEC = 7 * 86400                                # автокопия раз в неделю, секунд
RETENTION_SEC = 365 * 86400                                 # срок хранения: год, секунд


def get_flag(key, default):
    """Читает настройку «да/нет». Если её ещё нет, возвращает default."""
    con = storage.connect()                                 # база для чтения
    try:
        value = storage.get_setting(con, key, "1" if default else "0")  # значение строкой
    finally:
        con.close()                                         # базу закрываем всегда
    return value == "1"                                     # превращаем в логическое значение


def set_flag(key, on):
    """Записывает настройку «да/нет»."""
    con = storage.connect()                                 # база для записи
    try:
        storage.set_setting(con, key, "1" if on else "0")   # сохраняем 1 или 0
    finally:
        con.close()                                         # базу закрываем всегда


def backup_now():
    """Создаёт копию базы прямо сейчас и запоминает время. Возвращает путь к копии."""
    path = storage.make_backup()                            # создаём копию и удаляем лишние старые
    con = storage.connect()                                 # база для записи времени
    try:
        storage.set_setting(con, LAST_BACKUP_KEY, str(time.time()))  # запоминаем момент копии
    finally:
        con.close()                                         # базу закрываем всегда
    return path                                             # отдаём путь вызывающему коду


def auto_backup_if_due():
    """Если автокопии включены и прошла неделя, делает копию. Возвращает путь или None."""
    if not get_flag("auto_backup", True):                   # автокопии выключены в настройках
        return None                                         # ничего не делаем
    con = storage.connect()                                 # база для чтения времени
    try:
        last = float(storage.get_setting(con, LAST_BACKUP_KEY, "0"))  # время прошлой копии
    finally:
        con.close()                                         # базу закрываем всегда
    if time.time() - last >= BACKUP_EVERY_SEC:              # копия устарела
        return backup_now()                                 # делаем новую
    return None                                             # пока рано


def export_to(path, d_from=None, d_to=None):
    """Экспортирует историю за период в CSV. Без границ — вся история. Возвращает число дней."""
    return exporter.export_csv(path, d_from, d_to)          # вся логика в модуле exporter


def delete_older_than_year():
    """Удаляет данные старше года. Возвращает момент, до которого удалено.

    Сначала создаётся копия базы. Если копию не удалось сделать, исключение пробрасывается,
    и ничего не удаляется.
    Удаляются: отрезки работы, которые начались раньше границы; завершённые периоды задач, начатые раньше границы;
    задачи, у которых не осталось ни одного периода. Текущий период задачи не трогается.
    История порога простоя (idle_limit_log) не удаляется: по ней считается порог в начале оставшихся дней."""
    cutoff = time.time() - RETENTION_SEC                    # граница: год назад
    storage.make_backup("before-delete")                    # отдельная страховочная копия; без неё не удаляем
    con = storage.connect()                                 # база для удаления
    try:
        storage.delete_before(con, cutoff)                  # отрезки работы, начатые раньше границы
        tasks.delete_periods_before(con, cutoff)            # периоды задач и задачи без времени
    finally:
        con.close()                                         # базу закрываем всегда
    return cutoff                                           # возвращаем границу


def open_data_folder():
    """Открывает папку с данными в проводнике."""
    os.startfile(str(storage.data_dir()))                   # функция Windows для открытия папки


def open_folder(folder):
    """Открывает указанную папку в проводнике."""
    os.startfile(str(folder))                               # функция Windows для открытия папки


def open_backups_folder():
    """Открывает папку резервных копий и создаёт её, если её нет."""
    folder = storage.data_dir() / "backups"                 # папка копий
    folder.mkdir(exist_ok=True)                             # создаём, если нужно
    os.startfile(str(folder))                               # открываем в проводнике


def open_log():
    """Открывает журнал событий. Возвращает False, если журнала ещё нет."""
    path = storage.data_dir() / "worktime.log"              # файл журнала
    if not path.exists():                                   # журнал ещё не создан
        return False                                        # сообщаем вызывающему коду
    os.startfile(str(path))                                 # открываем в программе по умолчанию
    return True                                             # всё в порядке


def restore_backup(path):
    """Восстанавливает данные из копии. Возвращает путь к копии прежнего состояния."""
    safety = storage.restore_live(path)
    tasks.reset_cache()                                     # в старой копии таблицы задач могли быть другими
    return safety


def delete_task(name):
    """Удаляет задачу, сначала сохранив копию базы. Если копию сделать не удалось, ничего не удаляется."""
    storage.make_backup("before-task-delete")
    tasks.delete_task(name)
