"""
collector.py — сборщик. Раз в секунду определяет состояние компьютера и пишет отрезки в базу.

Правила:
- ввод был меньше 2 минут назад -> 'work', записываем активную программу;
- ввода не было 2 минуты и больше -> 'idle'. Весь промежуток с момента последнего ввода,
  включая первые 2 минуты, считается простоем;
- пауза между опросами (сон, выключение) и пауза учёта -> 'nodata' (нет данных), а не простой.
  Такой промежуток не входит ни в работу, ни в простой.
"""


import logging                      # журнал событий программы
import ctypes                       # вызовы функций Windows (WinAPI)
import time                         # текущее время и паузы
from ctypes import wintypes         # типы WinAPI: DWORD, HWND, HANDLE, UINT

import storage                      # работа с базой
from storage import WORK, IDLE, NODATA                      # состояния: работа, простой, нет данных

log = logging.getLogger("worktime") # журнал событий: сюда пишет и сборщик, и программа

IDLE_LIMIT = float(storage.DEFAULT_IDLE_LIMIT)  # порог по умолчанию, секунд; реальное значение берётся из настроек
SETTINGS_CHECK_INTERVAL = 30.0      # как часто сборщик перечитывает порог из базы, секунд
RESTART_DELAY = 5.0                 # пауза перед перезапуском сборщика после сбоя, секунд
ERROR_NOTICE_EVERY = 600.0          # не показывать уведомления об сбоях чаще, чем раз в 10 минут
SAMPLE_INTERVAL = 1.0               # период опроса, секунд
GAP_LIMIT = 30.0                     # если между опросами прошло больше секунд, это пауза (сон или выключение)
FLUSH_INTERVAL = 10.0               # как часто сохранять открытый отрезок в базу, секунд
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000  # право на чтение имени процесса

user32 = ctypes.windll.user32       # библиотека окон и ввода
kernel32 = ctypes.windll.kernel32   # библиотека процессов и системы

user32.GetForegroundWindow.restype = wintypes.HWND       # возвращаем указатель на окно целиком, без обрезания
kernel32.OpenProcess.restype = wintypes.HANDLE            # то же для дескриптора процесса
kernel32.GetTickCount64.restype = ctypes.c_ulonglong      # миллисекунды с запуска системы, 64 бита


class LASTINPUTINFO(ctypes.Structure):
    """Структура WinAPI: время последнего ввода в миллисекундах системного счётчика."""
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]  # размер структуры и время ввода


def idle_seconds():
    """Возвращает, сколько секунд прошло с последнего нажатия клавиши или движения мыши."""
    info = LASTINPUTINFO()                                  # создаём структуру
    info.cbSize = ctypes.sizeof(LASTINPUTINFO)              # WinAPI требует указать её размер
    if not user32.GetLastInputInfo(ctypes.byref(info)):     # спрашиваем у системы время последнего ввода
        return 0.0                                          # если не получилось, считаем, что ввод только что был
    now_ms = kernel32.GetTickCount64() & 0xFFFFFFFF         # текущее время, младшие 32 бита (как dwTime)
    return ((now_ms - info.dwTime) & 0xFFFFFFFF) / 1000.0   # разница в мс с учётом переполнения, переводим в секунды


def foreground_app():
    """Возвращает имя exe-файла программы, которая сейчас активна на экране."""
    hwnd = user32.GetForegroundWindow()                     # окно, которое сейчас в фокусе
    if not hwnd:                                            # окна нет
        return "неизвестно"
    pid = wintypes.DWORD()                                  # сюда запишется ID процесса
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))  # по окну получаем ID процесса
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)  # открываем процесс для чтения
    if not handle:                                          # не хватило прав (системный процесс)
        return "неизвестно"
    try:
        size = wintypes.DWORD(1024)                         # размер буфера для пути
        buf = ctypes.create_unicode_buffer(1024)            # буфер под полный путь к exe
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value.replace("\\", "/").split("/")[-1]  # оставляем только имя файла, например chrome.exe
        return "неизвестно"
    finally:
        kernel32.CloseHandle(handle)                        # всегда закрываем дескриптор процесса


class Current:
    """Открытый отрезок, который сейчас пишется в базу."""

    def __init__(self, row_id, started, state, app):
        self.row_id = row_id                                # номер строки в базе
        self.started = started                              # момент начала
        self.state = state                                  # WORK или IDLE
        self.app = app                                      # программа (для простоя пусто)


class Collector:
    """Сборщик: хранит открытый отрезок и решает, что записать."""

    def __init__(self):
        self.con = None                                     # соединение с базой (создаётся в потоке сборщика)
        self.cur = None                                     # открытый отрезок или None
        self.floor = 0.0                                    # до какого момента всё уже записано
        self.last_tick = 0.0                                # время предыдущего опроса
        self.last_flush = 0.0                               # время последнего сохранения открытого отрезка
        self.running = True                                 # сборщик работает с момента создания; выключает его quit_app
        self.idle_limit = IDLE_LIMIT                        # текущий порог простоя, секунд
        self.last_settings_check = 0.0                      # когда последний раз читали порог из базы
        self.on_error = lambda text: None                   # функция, которой сообщаем об сбое (задаёт main)
        self.last_error_notice = 0.0                        # когда последний раз показывали уведомление о сбое
        self.paused = False                                 # пауза учёта: пока True, отрезки не пишутся
        self.pause_from = None                              # момент начала текущей паузы или None
        self.generation = storage.generation                # с какой версией базы работаем

    # ---------- низкоуровневые операции с отрезками ----------

    def _open(self, state, app, started):
        """Открывает новый отрезок. Начало не раньше уже записанного времени."""
        started = max(started, self.floor)                  # не пишем поверх уже записанного
        row_id = storage.insert_segment(self.con, started, started, state, app)  # строка пока нулевой длины
        self.cur = Current(row_id, started, state, app)     # запоминаем открытый отрезок
        self.floor = started                                # записано до его начала

    def _close(self, ended):
        """Закрывает открытый отрезок на момент ended."""
        ended = max(ended, self.cur.started)                # отрезок не может стать отрицательным
        storage.set_end(self.con, self.cur.row_id, ended)   # фиксируем конец в базе
        self.floor = ended                                  # всё до этого момента записано
        self.cur = None                                     # открытого отрезка больше нет

    def _fill_idle(self, a, b):
        """Заполняет промежуток [a, b] простоем: сон, выключение, запуск программы."""
        if self.cur:                                        # если что-то было открыто
            self._close(a)                                  # закрываем его на начале паузы
        started = max(a, self.floor)                        # не пишем поверх уже записанного
        storage.write_span(self.con, started, b, NODATA)    # пауза (сон, выключение) пишется как «нет данных», разрезается по полуночи
        self.floor = b                                      # теперь записано до текущего момента

    # ---------- основной шаг ----------

    def tick(self, now):
        """Один шаг под замком: во время восстановления из копии сборщик ждёт."""
        with storage.DB_LOCK:
            if self.generation != storage.generation:       # базу заменили копией
                self._after_restore(now)
            self._step(now)

    def _after_restore(self, now):
        """Забывает открытый отрезок старой базы. Время после копии записывается как «нет данных»."""
        self.generation = storage.generation
        self.cur = None
        self.pause_from = None
        self.floor = storage.last_end(self.con) or now
        if now > self.floor:
            self._fill_idle(self.floor, now)
        self.idle_limit = storage.get_idle_limit(self.con, now)
        self.last_tick = now

    def _start_idle(self, last_input, now):
        """Начинает простой с последнего ввода. Если после него успели записать работу
        (выскочило другое окно), эта работа заменяется простоем."""
        started = storage.cut_work_after(self.con, last_input)
        self.cur = None
        self.floor = started
        if storage.local_day(started) != storage.local_day(now):  # простой начался до полуночи
            midnight = storage.next_midnight(started)
            storage.write_span(self.con, started, midnight, IDLE)
            started = self.floor = midnight
        self._open(IDLE, "", started)

    def _step(self, now):
        """Один шаг: определяет состояние в момент now и обновляет отрезки."""
        if now - self.last_tick > GAP_LIMIT:                # между опросами прошло слишком много времени
            self._fill_idle(self.last_tick, now)            # это был сон или выключение: записываем простой
        self.last_tick = now                                # запоминаем момент этого опроса

        if self.paused:                                     # пауза: ничего не пишем, но отмечаемся
            if self.pause_from is None:                     # пауза только что началась
                if self.cur:
                    self._close(now)                        # закрываем открытый отрезок на этом моменте
                self.pause_from = now                       # запоминаем начало паузы
            if now - getattr(self, "last_heartbeat", 0.0) >= 10:  # сторож должен видеть, что сборщик жив
                storage.set_setting(self.con, "heartbeat", str(now))
                self.last_heartbeat = now
            return
        if self.pause_from is not None:                     # пауза закончилась
            self._fill_idle(self.pause_from, now)           # промежуток паузы пишем как «нет данных»
            self.pause_from = None

        if self.cur and storage.local_day(self.cur.started) != storage.local_day(now):  # наступила полночь
            midnight = storage.next_midnight(self.cur.started)  # момент полуночи
            state, app = self.cur.state, self.cur.app       # запоминаем, что шло до полуночи
            self._close(midnight)                           # закрываем вчерашний отрезок на полуночи
            self._open(state, app, midnight)                # сразу открываем такой же отрезок уже нового дня

        idle = idle_seconds()                               # сколько секунд прошло с последнего ввода
        last_input = now - idle                             # момент последнего ввода
        if idle >= self.idle_limit:                         # ввода не было дольше текущего порога
            want, app = IDLE, ""                            # нужен простой
        else:                                               # ввод был недавно
            want, app = WORK, foreground_app()              # нужна работа в активной программе

        if self.cur is None:                                # открытого отрезка нет (старт или после паузы)
            self._open(want, app, last_input)
        elif want == IDLE and self.cur.state == WORK:       # пользователь отошёл
            self._start_idle(last_input, now)
        elif want != self.cur.state:                        # сменилось состояние: простой -> работа
            self._close(last_input)                         # граница — момент последнего ввода
            self._open(want, app, last_input)
        elif want == WORK and app != self.cur.app:          # в работе сменилась программа
            self._close(now)                                # граница — текущий момент
            self._open(WORK, app, now)

        if self.cur and now - self.last_flush >= FLUSH_INTERVAL:  # пора сохранить открытый отрезок
            storage.set_end(self.con, self.cur.row_id, now) # временный конец отрезка = сейчас
            self.last_flush = now                           # запоминаем время сохранения
        if now - getattr(self, "last_heartbeat", 0.0) >= 10:  # раз в 10 секунд отмечаем, что сборщик работает
            storage.set_setting(self.con, "heartbeat", str(now))  # время последней отметки в базе
            self.last_heartbeat = now                       # запоминаем время отметки в памяти

            
    def stop(self, now=None):
        """Закрывает открытый отрезок. Аргумент now нужен тестам; в программе он не передаётся."""
        now = time.time() if now is None else now           # момент остановки
        if self.cur:                                        # если отрезок открыт
            self._close(now)                                # закрываем его

    def _reset(self):
        """Сбрасывает состояние после сбоя: закрывает базу и забывает открытый отрезок."""
        try:
            if self.con is not None:                        # если база была открыта
                self.con.close()                            # закрываем её
        except Exception:                                   # ошибка при закрытии не важна
            pass                                            # игнорируем
        self.con = None                                     # соединения больше нет
        self.cur = None                                     # открытый отрезок забываем: он уже записан в базе

    def _run_once(self):
        """Один запуск цикла: открывает базу, заполняет пропуск простоем и работает, пока running = True."""
        self.con = storage.connect()                        # своё соединение с базой в этом потоке
        self.generation = storage.generation
        now = time.time()                                   # текущее время
        last = storage.last_end(self.con)                   # когда в последний раз что-то записывали
        self.floor = last if last else now                  # до этого момента всё уже записано
        if now > self.floor:                                # программа не работала с прошлого раза
            self._fill_idle(self.floor, now)                # этот промежуток считаем простоем
        self.idle_limit = storage.get_idle_limit(self.con, now)  # читаем текущий порог из настроек
        self.last_tick = now                                # первый опрос — сейчас
        self.last_flush = now                               # последнее сохранение — сейчас
        self.last_settings_check = now                      # порог только что прочитан
        while self.running:                                 # крутимся, пока не остановят
            now = time.time()                               # текущее время
            if now - self.last_settings_check >= SETTINGS_CHECK_INTERVAL:  # пора перечитать порог
                self.idle_limit = storage.get_idle_limit(self.con, now)    # новое значение порога
                self.last_settings_check = now              # запоминаем время проверки
            self.tick(now)                                  # один шаг сборщика
            time.sleep(SAMPLE_INTERVAL)                     # ждём секунду
        self.stop()                                         # штатная остановка: закрываем открытый отрезок
        self._reset()                                       # закрываем базу

    def run(self):
        """Главный цикл сборщика с перезапуском после сбоя. Работает в отдельном потоке."""
        while self.running:                                 # пока программа работает
            try:
                self._run_once()                            # штатный запуск цикла
                return                                      # вышли по команде остановки
            except Exception as exc:                        # любая ошибка в цикле
                log.exception("Сбой сборщика, перезапуск через %s с", RESTART_DELAY)  # пишем в журнал со стеком
                self._reset()                               # приводим состояние в порядок
                if time.time() - self.last_error_notice > ERROR_NOTICE_EVERY:  # уведомляем не чаще раза в 10 минут
                    self.last_error_notice = time.time()    # запоминаем время уведомления
                    try:                                    # уведомление не должно останавливать сборщик
                        self.on_error("Сбор данных перезапущен после ошибки. Подробности в журнале событий.")  # сообщаем пользователю
                    except Exception:                       # если уведомление тоже сломалось
                        log.exception("Не удалось показать уведомление о сбое")  # пишем в журнал и продолжаем
                time.sleep(RESTART_DELAY)                   # небольшая пауза перед новой попыткой