"""
guard.py — сторож WorkTime. Отдельный процесс без окна следит за программой.
Если WorkTime завершился не через «Выход из WorkTime» (закрыт в диспетчере задач, снят сбоем),
сторож пишет это в журнал и запускает программу снова в трее.
Сторож завершается сам, когда программа закрыта штатно или перезапуск выключен в настройках.
"""

import ctypes                                               # вызовы WinAPI для ожидания процесса
import logging                                              # журнал событий
import os                                                   # путь и pid текущего процесса
import subprocess                                           # запуск программы без окна
import sys                                                  # признак собранного exe и путь к Python
import time                                                 # паузы и время перезапусков

import storage                                              # настройки в базе

log = logging.getLogger("worktime")                         # общий журнал программы
SYNCHRONIZE = 0x00100000                                    # право ждать завершения процесса
WAIT_TIMEOUT = 0x00000102                                   # ответ WinAPI: процесс ещё работает
INFINITE = 0xFFFFFFFF                                       # ждать без ограничения
DETACHED_PROCESS = 0x00000008                               # процесс без привязки к консоли
CREATE_NO_WINDOW = 0x08000000                               # без окна консоли
RESTART_PAUSE = 3                                           # пауза перед перезапуском, секунд
MAX_RESTARTS_PER_HOUR = 5                                   # больше перезапусков за час не делаем
GUARD_KEY = "guard_pid"                                     # настройка: pid работающего сторожа
CLEAN_KEY = "clean_exit"                                    # настройка: "1" после штатного выхода
RESTART_KEY = "auto_restart"                                # настройка: перезапускать ли программу


def _kernel():
    """Функции WinAPI для работы с процессами."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)      # системная библиотека Windows
    k.OpenProcess.restype = ctypes.c_void_p                 # дескриптор процесса
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.WaitForSingleObject.restype = ctypes.c_uint32
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k


def process_alive(pid):
    """Истина, если процесс с таким pid сейчас работает."""
    if not pid:                                             # pid не задан
        return False
    k = _kernel()
    h = k.OpenProcess(SYNCHRONIZE, False, pid)              # пробуем открыть процесс
    if not h:                                               # процесса нет
        return False
    try:
        return k.WaitForSingleObject(h, 0) == WAIT_TIMEOUT  # не завершился — значит работает
    finally:
        k.CloseHandle(h)                                    # дескриптор закрываем всегда


def wait_exit(pid):
    """Ждёт завершения процесса. Возвращает сразу, если процесса уже нет."""
    k = _kernel()
    h = k.OpenProcess(SYNCHRONIZE, False, pid)
    if not h:                                               # процесс уже завершён
        return
    try:
        k.WaitForSingleObject(h, INFINITE)                  # ждём без таймаута, без опроса
    finally:
        k.CloseHandle(h)


def launch_command(extra):
    """Команда запуска этой же программы с дополнительными аргументами."""
    if getattr(sys, "frozen", False):                       # собранный WorkTime.exe
        return [sys.executable, *extra]
    return [sys.executable, os.path.abspath(sys.argv[0]), *extra]  # main.py через Python


def _spawn(extra):
    """Запускает программу отдельным процессом без окна и возвращает его."""
    return subprocess.Popen(launch_command(extra),
                            creationflags=DETACHED_PROCESS | CREATE_NO_WINDOW,
                            close_fds=True)


def _read(key, default=None):
    """Читает настройку из базы."""
    con = storage.connect()
    try:
        return storage.get_setting(con, key, default)
    finally:
        con.close()


def _write(key, value):
    """Записывает настройку в базу."""
    con = storage.connect()
    try:
        storage.set_setting(con, key, str(value))
    finally:
        con.close()


def ensure_running():
    """Запускает сторожа, если он ещё не работает. Вызывается из главной программы."""
    if os.name != "nt":                                     # сторож только для Windows
        return
    try:
        pid = int(_read(GUARD_KEY, "0") or 0)               # pid сторожа из прошлого запуска
    except ValueError:
        pid = 0
    if process_alive(pid):                                  # сторож уже работает
        return
    _spawn(["--guard", str(os.getpid())])                   # запускаем сторожа и следим за этим процессом


def run(pid):
    """Цикл сторожа: ждёт выхода программы и при аварийном завершении перезапускает её."""
    import applog                                           # журнал нужен и сторожу
    applog.setup()                                          # пишем в тот же журнал
    _write(GUARD_KEY, os.getpid())                          # отмечаем, что сторож работает
    log.info("Сторож запущен, следит за процессом WorkTime %s", pid)
    restarts = []                                           # времена перезапусков за последний час
    while True:
        wait_exit(pid)                                      # ждём, пока программа закроется
        if _read(CLEAN_KEY) == "1":                         # закрыли через «Выход»
            log.info("WorkTime закрыт штатно, сторож завершает работу")
            break
        if _read(RESTART_KEY, "1") != "1":                  # перезапуск выключен в настройках
            log.warning("WorkTime завершился аварийно, автоперезапуск выключен в настройках")
            break
        now = time.time()
        restarts = [t for t in restarts if now - t < 3600]  # оставляем перезапуски за час
        if len(restarts) >= MAX_RESTARTS_PER_HOUR:          # защита от бесконечного цикла
            log.error("WorkTime завершался аварийно %s раз за час, сторож перестал перезапускать его",
                      len(restarts))
            break
        restarts.append(now)                                # запоминаем перезапуск
        log.warning("WorkTime завершился аварийно, перезапускаю в трее")
        time.sleep(RESTART_PAUSE)                           # небольшая пауза перед запуском
        pid = _spawn(["--tray"]).pid                        # запускаем программу заново и следим за ней
    _write(GUARD_KEY, "0")                                  # сторожа больше нет
