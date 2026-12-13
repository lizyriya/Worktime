"""
storage.py — хранение данных о работе в SQLite.

Таблица segments: каждая строка — отрезок одного состояния, 'work' или 'idle'.
Простой включает сон, выключение и блокировку компьютера.
Отрезок никогда не пересекает полночь по местному времени,
поэтому выборка за день — простой диапазон по started_at.
"""
import shutil                                               # копирование файла базы при восстановлении
import threading                                            # замок на время восстановления базы
import time                                                 # текущее время для записи изменений порога
import os                                   # переменные окружения, в частности APPDATA
import sqlite3                              # встроенная база данных SQLite
from datetime import datetime, timedelta    # работа с местным временем
from pathlib import Path                    # удобная работа с путями


WORK = "work"                               # состояние: работа
IDLE = "idle"                               # состояние: простой (включая сон, выключение, блокировку)
NODATA = "nodata"                           # состояние: нет данных (сон, выключение, участки без записи)


def data_dir():
    """Возвращает папку данных %APPDATA%\\WorkTime и создаёт её, если её нет."""
    base = os.environ.get("APPDATA") or str(Path.home())  # папка AppData\Roaming; запасной вариант — домашняя папка
    path = Path(base) / "WorkTime"                         # папка приложения внутри неё
    path.mkdir(parents=True, exist_ok=True)                # создаём папку; если она уже есть, ошибки не будет
    return path                                            # отдаём путь


DB_FILE = data_dir() / "worktime.db"                       # файл базы данных


_schema_ready_for = None                                   # для какого файла базы схема уже проверена в этом процессе

DB_LOCK = threading.RLock()                                # сборщик и восстановление из копии не пишут одновременно
generation = 0                                             # растёт после восстановления: сборщик начинает заново


def _create_schema(con):
    """Создаёт таблицы и индексы, если их нет. Вызывается не при каждом подключении, а один раз на процесс."""
    con.execute("""CREATE TABLE IF NOT EXISTS segments (   -- таблица отрезков времени
        id         INTEGER PRIMARY KEY AUTOINCREMENT,      -- номер строки
        started_at REAL NOT NULL,                          -- начало, unix-время в секундах
        ended_at   REAL NOT NULL,                          -- конец, unix-время в секундах
        state      TEXT NOT NULL,                          -- 'work' или 'idle'
        app        TEXT NOT NULL DEFAULT ''                -- имя exe-файла программы; для простоя пусто
    )""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_segments_start ON segments(started_at)")  # индекс ускоряет выборку по дням
    con.execute("""CREATE TABLE IF NOT EXISTS settings (   -- служебные настройки: ключ и значение
        key   TEXT PRIMARY KEY,                            -- имя настройки
        value TEXT NOT NULL                                -- значение настройки
    )""")
    _ensure_limit_table(con)                               # таблица истории порога простоя
    con.commit()                                           # фиксируем создание таблиц


def connect():
    """Открывает базу и создаёт таблицы, если их ещё нет. Возвращает соединение.
    Схема проверяется один раз на процесс; если файл базы пропал, она создаётся заново."""
    global _schema_ready_for
    key = str(DB_FILE)                                     # путь к базе
    fresh = not DB_FILE.exists()                           # файла нет: sqlite создаст пустой, схему надо заново
    con = sqlite3.connect(DB_FILE, timeout=10)             # открываем файл; timeout — ждать до 10 с, если база занята
    con.execute("PRAGMA journal_mode=WAL")                 # режим WAL: окно может читать базу, пока сборщик пишет
    if fresh or _schema_ready_for != key:                  # схему ещё не проверяли или файл новый
        _create_schema(con)
        _schema_ready_for = key
    return con                                             # возвращаем соединение


def local_day(ts):
    """Календарная дата (местное время), в которую попадает момент ts."""
    return datetime.fromtimestamp(ts).date()               # переводим unix-время в дату


def next_midnight(ts):
    """Unix-время ближайшей полуночи (местное время), которая идёт после момента ts."""
    dt = datetime.fromtimestamp(ts)                        # местное время момента ts
    midnight = dt.replace(hour=0, minute=0, second=0, microsecond=0)  # обнуляем время: начало текущего дня
    return (midnight + timedelta(days=1)).timestamp()      # начало следующего дня в unix-времени


def insert_segment(con, started, ended, state, app=""):
    """Добавляет отрезок и возвращает его номер. Отрезок не должен пересекать полночь."""
    cur = con.execute(
        "INSERT INTO segments (started_at, ended_at, state, app) VALUES (?, ?, ?, ?)",
        (started, ended, state, app),                      # значения передаём отдельно, это защищает от ошибок в запросе
    )
    con.commit()                                           # сохраняем на диск
    return cur.lastrowid                                   # номер новой строки


def set_end(con, row_id, ended):
    """Меняет конец уже записанного отрезка по его номеру."""
    con.execute("UPDATE segments SET ended_at = ? WHERE id = ?", (ended, row_id))  # обновляем строку
    con.commit()                                           # сохраняем


def write_span(con, started, ended, state, app=""):
    """Записывает промежуток целиком, разрезая его на куски по полуночи."""
    pos = started                                          # текущая точка записи
    while pos < ended:                                     # пока остались непрописанные секунды
        piece_end = min(next_midnight(pos), ended)         # конец куска: полночь или конец промежутка
        con.execute(
            "INSERT INTO segments (started_at, ended_at, state, app) VALUES (?, ?, ?, ?)",
            (pos, piece_end, state, app),                  # пишем кусок
        )
        pos = piece_end                                    # переходим к следующему куску
    con.commit()                                           # сохраняем все куски разом


def last_end(con):
    """Время конца самого позднего отрезка или None, если база пустая."""
    row = con.execute("SELECT MAX(ended_at) FROM segments").fetchone()  # максимум по колонке конца
    return row[0]                                          # None, если строк ещё нет


def segments_between(con, a, b):
    """Все отрезки, которые пересекаются с промежутком [a, b], по порядку начала."""
    return con.execute(
        """SELECT started_at, ended_at, state, app FROM segments
           WHERE ended_at > ? AND started_at < ? ORDER BY started_at""",
        (a, b),                                            # границы промежутка
    ).fetchall()                                           # список кортежей (начало, конец, состояние, программа)


def oldest_start(con):
    """Время начала самого раннего отрезка или None, если данных нет."""
    return con.execute("SELECT MIN(started_at) FROM segments").fetchone()[0]  # минимум по колонке начала


def delete_before(con, ts):
    """Удаляет все отрезки, которые начались раньше момента ts."""
    con.execute("DELETE FROM segments WHERE started_at < ?", (ts,))  # удаляем старые строки
    con.commit()                                           # сохраняем


def get_setting(con, key, default=None):
    """Читает служебную настройку или возвращает default, если её нет."""
    row = con.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()  # ищем ключ
    return row[0] if row else default                      # значение или запасной вариант


def set_setting(con, key, value):
    """Сохраняет служебную настройку: создаёт её или обновляет."""
    con.execute(
        """INSERT INTO settings (key, value) VALUES (?, ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (key, value),                                      # вставка, а если ключ уже есть — обновление
    )
    con.commit()                                           # сохраняем



BACKUP_KEEP = 8                                             # сколько последних копий хранить


BACKUP_KINDS = {                                            # префикс имени -> что это за копия
    "worktime": "обычная",
    "before-delete": "перед удалением старых данных",
    "before-restore": "перед восстановлением",
    "before-task-delete": "перед удалением задачи",
}
SAFETY_KEEP = 3                                             # сколько страховочных копий каждого вида хранить


def make_backup(prefix="worktime"):
    """Создаёт копию базы в папке backups и удаляет лишние старые копии того же вида. Возвращает путь к копии.
    Страховочные копии (перед удалением и восстановлением) обычные копии не вытесняют."""
    folder = data_dir() / "backups"                         # папка копий внутри папки данных
    folder.mkdir(exist_ok=True)                             # создаём папку, если её нет
    target = folder / f"{prefix}-{datetime.now():%Y%m%d-%H%M%S-%f}.db"  # имя с датой и временем
    src = connect()                                         # открываем рабочую базу
    dst = sqlite3.connect(target)                           # создаём файл копии
    try:
        src.backup(dst)                                     # копируем данные штатным механизмом SQLite
    finally:
        dst.close()                                         # закрываем файл копии
        src.close()                                         # закрываем рабочую базу
    copies = sorted(folder.glob(f"{prefix}-*.db"))          # копии этого вида (имя сортируется по дате)
    keep = BACKUP_KEEP if prefix == "worktime" else SAFETY_KEEP
    for old in copies[:-keep]:                              # всё, что старше последних keep
        old.unlink()                                        # удаляем лишнее
    return target                                           # возвращаем путь к созданной копии
# ---------- порог простоя ----------

DEFAULT_IDLE_LIMIT = 120                                    # порог простоя по умолчанию, секунд (2 минуты)


def _ensure_limit_table(con):
    """Создаёт таблицу истории порога простоя, если её ещё нет."""
    con.execute("""CREATE TABLE IF NOT EXISTS idle_limit_log (  -- история изменений порога
        changed_at REAL NOT NULL,                           -- момент, с которого порог действует (unix-время)
        seconds    INTEGER NOT NULL                         -- порог простоя в секундах
    )""")


def get_idle_limit(con, ts=None):
    """Порог простоя, который действовал в момент ts (по умолчанию — сейчас)."""
    if ts is None:                                          # момент не передан
        ts = time.time()                                    # берём текущее время
    row = con.execute(
        "SELECT seconds FROM idle_limit_log WHERE changed_at <= ? ORDER BY changed_at DESC LIMIT 1",
        (ts,),                                              # последнее изменение не позже ts
    ).fetchone()
    return int(row[0]) if row else DEFAULT_IDLE_LIMIT       # если изменений не было, действует значение по умолчанию


def set_idle_limit(con, seconds):
    """Меняет порог простоя. Новое значение действует с текущего момента; одинаковое не записывается."""
    if get_idle_limit(con) == seconds:                      # значение не меняется
        return                                              # ничего не пишем
    con.execute("INSERT INTO idle_limit_log (changed_at, seconds) VALUES (?, ?)",
                (time.time(), seconds))                     # запоминаем значение и момент изменения
    con.commit()                                            # сохраняем


def idle_limit_changes(con, a, b):
    """Изменения порога внутри промежутка [a, b): список (момент, секунды) по порядку."""
    return con.execute(
        "SELECT changed_at, seconds FROM idle_limit_log "
        "WHERE changed_at >= ? AND changed_at < ? ORDER BY changed_at",
        (a, b),                                             # границы промежутка
    ).fetchall()                                            # список кортежей


# ---------- проверка базы и восстановление ----------

def integrity_ok():
    """Проверяет базу штатной командой SQLite. Возвращает (истина, текст результата)."""
    try:
        con = sqlite3.connect(DB_FILE, timeout=10)          # открываем файл базы
        try:
            result = con.execute("PRAGMA integrity_check").fetchone()[0]  # 'ok', если всё в порядке
        finally:
            con.close()                                     # закрываем в любом случае
    except sqlite3.DatabaseError as exc:                    # файл не похож на базу
        return False, str(exc)                              # возвращаем причину
    return result == "ok", result                           # истина, если проверка прошла


def latest_backup():
    """Самая свежая копия из папки backups или None, если копий нет."""
    copies = [path for path, kind in list_backups() if kind != BACKUP_KINDS["before-restore"]]
    return copies[0] if copies else None                    # последняя копия или None


def list_backups():
    """Все копии, новые сверху: список (путь, вид копии)."""
    folder = data_dir() / "backups"                         # папка копий
    found = [(path, kind) for prefix, kind in BACKUP_KINDS.items() for path in folder.glob(f"{prefix}-*.db")]
    return sorted(found, key=lambda x: x[0].stat().st_mtime, reverse=True)


def restore_live(backup):
    """Заменяет данные работающей базы данными из копии. Текущее состояние сначала сохраняется
    отдельной копией. Возвращает путь к этой страховочной копии. Повреждённая копия — ValueError."""
    global generation, _schema_ready_for
    src = sqlite3.connect(f"{Path(backup).resolve().as_uri()}?mode=ro", uri=True)  # копию только читаем
    try:
        try:
            ok = src.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        except sqlite3.DatabaseError:
            ok = False
        if not ok:
            raise ValueError("Файл копии повреждён")
        with DB_LOCK:                                       # сборщик ждёт, пока идёт замена
            keep_keys = ("guard_pid", "clean_exit", "last_backup")  # относятся к этому запуску, а не к данным
            con = connect()
            try:
                kept = {key: get_setting(con, key) for key in keep_keys}
            finally:
                con.close()
            safety = make_backup("before-restore")
            dst = sqlite3.connect(DB_FILE, timeout=10)
            try:
                src.backup(dst)                             # штатное копирование SQLite поверх рабочей базы
            finally:
                dst.close()
            _schema_ready_for = None                        # в старой копии может не быть новых таблиц
            con = connect()
            try:
                for key, value in kept.items():
                    if value is not None:
                        set_setting(con, key, value)
            finally:
                con.close()
            generation += 1
    finally:
        src.close()
    return safety


def cut_work_after(con, ts):
    """Убирает записанную работу позже момента ts, но не раньше конца последнего простоя или «нет данных».
    Возвращает момент, с которого освободилось время."""
    row = con.execute("SELECT MAX(ended_at) FROM segments WHERE state != ?", (WORK,)).fetchone()
    ts = max(ts, row[0] or ts)
    con.execute("DELETE FROM segments WHERE state = ? AND started_at >= ?", (WORK, ts))
    con.execute("UPDATE segments SET ended_at = ? WHERE state = ? AND ended_at > ?", (ts, WORK, ts))
    con.commit()
    return ts


def restore_from(backup):
    """Откладывает повреждённую базу в сторону с суффиксом .broken-дата и копирует туда backup."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")        # метка времени для имён файлов
    for suffix in ("", "-wal", "-shm"):                     # сама база и её служебные файлы WAL
        src = DB_FILE.with_name(DB_FILE.name + suffix)      # путь к файлу
        if src.exists():                                    # если такой файл есть
            src.rename(src.with_name(f"{src.name}.broken-{stamp}"))  # переименовываем, данные не удаляем
    shutil.copy2(backup, DB_FILE)                           # копируем резервную копию на место базы

# ---------- порог короткого переключения ----------

SHORT_SWITCH_DEFAULT = 15                                   # порог по умолчанию, секунд


def get_short_switch(con):
    """Порог короткого переключения в секундах. Если его ещё не меняли, возвращает значение по умолчанию."""
    value = get_setting(con, "short_switch", str(SHORT_SWITCH_DEFAULT))  # читаем настройку строкой
    return int(value)                                       # превращаем в целое число


def set_short_switch(con, seconds):
    """Сохраняет порог короткого переключения в секундах."""
    set_setting(con, "short_switch", str(int(seconds)))     # записываем строкой; set_setting сам делает commit