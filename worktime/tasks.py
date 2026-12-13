"""
tasks.py — отметки задач. Задача — название, периоды от начала до конца и комментарии.
Хранится в той же базе, что и отрезки работы.
"""

import time                                                 # текущее время для отметок
from bisect import bisect_right                             # быстрый поиск по отсортированному списку

import storage                                              # база

import reports                                              # разбор отрезков: обрезка, перекрытия

import sqlite3                                              # для колонки цвета
DEFAULT_PALETTE = ["#e07a5f", "#3d85c6", "#81b29a", "#f2cc8f", "#9b72aa", "#e09f3e"]  # цвета по умолчанию
def _ensure_tables(con):
    """Создаёт таблицы задач, если их ещё нет, и добавляет колонку цвета в старые базы."""
    con.execute("""CREATE TABLE IF NOT EXISTS tasks (       -- список задач
        id      INTEGER PRIMARY KEY AUTOINCREMENT,          -- номер задачи
        name    TEXT NOT NULL UNIQUE,                       -- название
        comment TEXT NOT NULL DEFAULT ''                    -- комментарий к задаче
    )""")
    con.execute("""CREATE TABLE IF NOT EXISTS task_periods (  -- периоды задач
        id         INTEGER PRIMARY KEY AUTOINCREMENT,       -- номер периода
        task_id    INTEGER NOT NULL,                        -- к какой задаче относится
        started_at REAL NOT NULL,                           -- начало, unix-время
        ended_at   REAL,                                    -- конец; NULL, пока задача идёт
        comment    TEXT NOT NULL DEFAULT ''                 -- комментарий к периоду
    )""")
    try:                                                    # пробуем добавить колонку цвета
        con.execute("ALTER TABLE tasks ADD COLUMN color TEXT NOT NULL DEFAULT ''")  # колонка цвета задачи
    except sqlite3.OperationalError:                        # колонка уже есть
        pass                                                # ничего не делаем
    con.commit()                                            # фиксируем изменения


_ensured_for = None                                        # для какого файла базы таблицы задач уже проверены


def ensure(con):
    """Проверяет таблицы задач один раз на процесс. Если файл базы пропал, проверяет заново."""
    global _ensured_for
    key = str(storage.DB_FILE)                              # путь к базе
    if _ensured_for == key and storage.DB_FILE.exists():    # уже проверяли и файл на месте
        return
    _ensure_tables(con)                                     # создаём и проверяем таблицы
    _ensured_for = key                                      # запоминаем, что проверено


def reset_cache():
    """Заставляет заново проверить таблицы задач (после восстановления из копии)."""
    global _ensured_for
    _ensured_for = None


def _comments(con):
    """Комментарии всех задач одним запросом: {название: комментарий}."""
    ensure(con)                                             # таблицы на месте
    return dict(con.execute("SELECT name, comment FROM tasks").fetchall())


def _task_id(con, name):
    """Номер задачи по названию; если задачи нет, создаёт её."""
    row = con.execute("SELECT id FROM tasks WHERE name = ?", (name,)).fetchone()  # ищем
    if row:                                                 # задача уже есть
        return row[0]                                       # возвращаем её номер
    cur = con.execute("INSERT INTO tasks (name) VALUES (?)", (name,))  # создаём задачу
    return cur.lastrowid                                    # номер новой задачи


def start(name):
    """Начинает задачу с текущего момента. Предыдущая задача, если она шла, завершается."""
    name = name.strip()                                     # убираем пробелы по краям
    if not name:                                            # название пустое
        raise ValueError("Пустое название задачи")
    con = storage.connect()                                 # база для записи
    try:
        ensure(con)                                         # таблицы на месте
        current = active(con)
        if current and current[1] == name:                  # эта задача уже идёт: новую сессию не открываем
            return
        now = time.time()                                   # момент начала
        con.execute("UPDATE task_periods SET ended_at = ? WHERE ended_at IS NULL", (now,))  # завершаем текущую
        tid = _task_id(con, name)                           # номер задачи
        con.execute("INSERT INTO task_periods (task_id, started_at) VALUES (?, ?)", (tid, now))  # новый период
        con.commit()                                        # сохраняем
    finally:
        con.close()                                         # базу закрываем всегда


def stop():
    """Завершает текущую задачу, если она идёт."""
    con = storage.connect()                                 # база для записи
    try:
        ensure(con)                                         # таблицы на месте
        con.execute("UPDATE task_periods SET ended_at = ? WHERE ended_at IS NULL", (time.time(),))
        con.commit()                                        # сохраняем
    finally:
        con.close()                                         # базу закрываем всегда


def active(con):
    """Текущая задача: (номер периода, название, начало) или None, если ничего не идёт."""
    ensure(con)                                             # таблицы на месте
    return con.execute(
        """SELECT p.id, t.name, p.started_at FROM task_periods p
           JOIN tasks t ON t.id = p.task_id
           WHERE p.ended_at IS NULL ORDER BY p.started_at DESC LIMIT 1""").fetchone()


def periods(con, a, b):
    """Периоды, которые пересекаются с промежутком [a, b): (номер, название, начало, конец, комментарий)."""
    ensure(con)                                             # таблицы на месте
    now = time.time()                                       # открытый период считаем до сейчас
    return con.execute(
        """SELECT p.id, t.name, p.started_at, COALESCE(p.ended_at, ?), p.comment
           FROM task_periods p JOIN tasks t ON t.id = p.task_id
           WHERE COALESCE(p.ended_at, ?) > ? AND p.started_at < ?
           ORDER BY p.started_at""",
        (now, now, a, b),                                   # параметры запроса
    ).fetchall()


def totals(con, a, b):
    """Время по задачам за промежуток [a, b): список (название, секунды), от большего к меньшему."""
    sums = {}                                               # название -> секунды
    for _pid, name, s, e, _comment in periods(con, a, b):   # каждый период
        s2, e2 = max(s, a), min(e, b)                       # обрезаем по промежутку
        if e2 > s2:                                         # если что-то осталось
            sums[name] = sums.get(name, 0.0) + (e2 - s2)    # добавляем время задаче
    return sorted(sums.items(), key=lambda x: x[1], reverse=True)


def task_comment(con, name):
    """Комментарий к задаче или пустая строка."""
    ensure(con)                                             # таблицы на месте
    row = con.execute("SELECT comment FROM tasks WHERE name = ?", (name,)).fetchone()
    return row[0] if row else ""


def set_task_comment(name, text):
    """Сохраняет комментарий к задаче."""
    con = storage.connect()                                 # база для записи
    try:
        ensure(con)                                         # таблицы на месте
        con.execute("UPDATE tasks SET comment = ? WHERE name = ?", (text, name))
        con.commit()                                        # сохраняем
    finally:
        con.close()                                         # базу закрываем всегда


def set_period_comment(pid, text):
    """Сохраняет комментарий к периоду."""
    con = storage.connect()                                 # база для записи
    try:
        ensure(con)                                         # таблицы на месте
        con.execute("UPDATE task_periods SET comment = ? WHERE id = ?", (text, pid))
        con.commit()                                        # сохраняем
    finally:
        con.close()                                         # базу закрываем всегда

def _color_for(tid, color):
    """Цвет задачи: выбранный пользователем или цвет из палитры по номеру задачи."""
    return color or DEFAULT_PALETTE[tid % len(DEFAULT_PALETTE)]  # пусто — берём из палитры


def task_colors(con):
    """Словарь {название задачи: цвет}."""
    ensure(con)                                             # таблицы на месте
    rows = con.execute("SELECT id, name, color FROM tasks").fetchall()  # все задачи
    return {name: _color_for(tid, color) for tid, name, color in rows}  # цвет каждой задачи


def set_task_color(name, color):
    """Сохраняет цвет задачи, например '#3d85c6'."""
    con = storage.connect()                                 # база для записи
    try:
        ensure(con)                                         # таблицы на месте
        con.execute("UPDATE tasks SET color = ? WHERE name = ?", (color, name))  # меняем цвет
        con.commit()                                        # сохраняем
    finally:
        con.close()                                         # базу закрываем всегда


def day_task_bars(con, a, b):
    """Периоды задач, обрезанные по промежутку [a, b): список (начало, конец, название, цвет)."""
    ensure(con)                                             # таблицы на месте
    now = time.time()                                       # открытый период считаем до сейчас
    rows = con.execute(
        """SELECT p.started_at, COALESCE(p.ended_at, ?), t.name, t.color, t.id
           FROM task_periods p JOIN tasks t ON t.id = p.task_id
           WHERE COALESCE(p.ended_at, ?) > ? AND p.started_at < ?
           ORDER BY p.started_at""",
        (now, now, a, b),                                   # параметры запроса
    ).fetchall()
    out = []                                                # результат
    for s, e, name, color, tid in rows:                     # каждый период
        s2, e2 = max(s, a), min(e, b)                       # обрезаем по промежутку
        if e2 > s2:                                         # если что-то осталось
            out.append((s2, e2, name, _color_for(tid, color)))  # добавляем с цветом задачи
    return out

def task_summary(con, a, b):
    """Сводка по задачам за промежуток [a, b): время, число сессий, первый старт, последний конец, комментарий."""
    ensure(con)                                             # таблицы на месте
    now = time.time()                                       # открытый период считаем до сейчас
    rows = con.execute(
        """SELECT t.name, p.started_at, COALESCE(p.ended_at, ?)
           FROM task_periods p JOIN tasks t ON t.id = p.task_id
           WHERE COALESCE(p.ended_at, ?) > ? AND p.started_at < ?
           ORDER BY t.name, p.started_at""",
        (now, now, a, b),                                   # параметры запроса
    ).fetchall()
    work = [(x, y) for x, y, st, _app in reports.resolve_overlaps(   # работа за весь период одним запросом
        reports.clip(storage.segments_between(con, a, b), a, b)) if st == storage.WORK]
    work_ends = [y for _x, y in work]                       # по возрастанию: отрезки не перекрываются
    summary = {}                                            # название задачи -> накопленная сводка
    for name, s, e in rows:                                 # каждый период задачи
        s2, e2 = max(s, a), min(e, b)                       # обрезаем по промежутку
        if e2 <= s2:                                        # после обрезки ничего не осталось
            continue                                        # пропускаем
        item = summary.setdefault(name, {                   # создаём запись, если задача встретилась впервые
            "name": name, "sec": 0.0, "work": 0.0, "sessions": 0, "first": s2, "last": e2})
        item["sec"] += e2 - s2                              # всё время от запуска до завершения
        i = bisect_right(work_ends, s2)                     # первый рабочий отрезок, который кончается позже начала
        while i < len(work) and work[i][0] < e2:
            item["work"] += min(work[i][1], e2) - max(work[i][0], s2)
            i += 1
        item["sessions"] += 1                               # считаем сессию
        item["first"] = min(item["first"], s2)              # самый ранний старт
        item["last"] = max(item["last"], e2)                # самый поздний конец
    result = sorted(summary.values(), key=lambda x: x["work"], reverse=True)  # от большего времени к меньшему
    comments = _comments(con)                               # комментарии всех задач одним запросом
    for item in result:                                     # добавляем комментарии
        item["comment"] = comments.get(item["name"], "")    # комментарий к задаче
    return result                                           # список словарей


def task_breakdown(con, a, b):
    """Разбивка по задачам за [a, b): всего, работа, простой, нет данных, сессии, старт и конец."""
    ensure(con)                                             # таблицы на месте
    now = time.time()                                       # открытый период считаем до сейчас
    rows = con.execute(                                     # все периоды, которые пересекают промежуток
        """SELECT t.name, p.started_at, COALESCE(p.ended_at, ?)
           FROM task_periods p JOIN tasks t ON t.id = p.task_id
           WHERE COALESCE(p.ended_at, ?) > ? AND p.started_at < ?
           ORDER BY t.name, p.started_at""",
        (now, now, a, b),                                   # параметры запроса
    ).fetchall()
    result = {}                                             # название -> накопленные данные
    for name, s, e in rows:                                 # каждый период задачи
        s2, e2 = max(s, a), min(e, b)                       # обрезаем по промежутку
        if e2 <= s2:                                        # ничего не осталось
            continue                                        # пропускаем
        segs = reports.resolve_overlaps(                    # убираем двойную запись времени
            reports.clip(storage.segments_between(con, s2, e2), s2, e2))  # отрезки внутри периода
        work = sum(y - x for x, y, st, _ in segs if st == storage.WORK)   # работа внутри периода
        idle = sum(y - x for x, y, st, _ in segs if st == storage.IDLE)   # простой внутри периода
        nodata = (e2 - s2) - work - idle                    # всё остальное: сон, выключение, участки без записи
        item = result.setdefault(name, {                    # запись задачи, создаём при первом появлении
            "name": name, "total": 0.0, "work": 0.0, "idle": 0.0,
            "nodata": 0.0, "sessions": 0, "first": s2, "last": e2})
        item["total"] += e2 - s2                            # всё время над задачей
        item["work"] += work                                # работа
        item["idle"] += idle                                # простой
        item["nodata"] += nodata                            # нет данных
        item["sessions"] += 1                               # ещё одна сессия
        item["first"] = min(item["first"], s2)              # самый ранний старт
        item["last"] = max(item["last"], e2)                # самый поздний конец
    out = sorted(result.values(), key=lambda x: x["total"], reverse=True)  # от большего к меньшему
    comments = _comments(con)                               # комментарии всех задач одним запросом
    for item in out:                                        # добавляем комментарии
        item["comment"] = comments.get(item["name"], "")    # комментарий к задаче
    return out                                              # список словарей

def recent_tasks(con, limit=50):
    """Задачи, отсортированные по времени последней работы, новые сверху. Возвращает список (название, момент)."""
    ensure(con)                                             # таблицы на месте
    now = time.time()                                       # для задачи, которая идёт, момент считаем как сейчас
    rows = con.execute(
        """SELECT t.name, MAX(COALESCE(p.ended_at, ?)) AS last_t
           FROM tasks t JOIN task_periods p ON p.task_id = t.id
           GROUP BY t.id
           ORDER BY last_t DESC
           LIMIT ?""",
        (now, limit),                                       # момент сейчас и ограничение по количеству
    ).fetchall()                                            # список кортежей (название, момент)
    return [(name, last_t) for name, last_t in rows]        # возвращаем список

def rename_task(name, new_name):
    """Переименовывает задачу. Цвет и комментарий сохраняются, потому что привязаны к строке задачи."""
    new_name = new_name.strip()                             # убираем пробелы по краям
    if not new_name:                                        # пустое название
        raise ValueError("Название не может быть пустым")
    if new_name == name:                                    # ничего не меняется
        return
    con = storage.connect()                                 # база для записи
    try:
        ensure(con)                                         # таблицы на месте
        try:
            cur = con.execute("UPDATE tasks SET name = ? WHERE name = ?", (new_name, name))
        except sqlite3.IntegrityError:                      # название уже занято другой задачей
            raise ValueError("Задача с таким названием уже есть")
        if cur.rowcount == 0:                               # задачи с таким именем нет
            raise ValueError("Задача не найдена")
        con.commit()                                        # сохраняем
    finally:
        con.close()                                         # базу закрываем всегда


def delete_task(name):
    """Удаляет задачу вместе со всеми её периодами. Время из истории тоже пропадает из сводок задач."""
    con = storage.connect()                                 # база для записи
    try:
        ensure(con)                                         # таблицы на месте
        row = con.execute("SELECT id FROM tasks WHERE name = ?", (name,)).fetchone()  # номер задачи
        if row is None:                                     # задачи уже нет
            return
        con.execute("DELETE FROM task_periods WHERE task_id = ?", (row[0],))  # сначала периоды
        con.execute("DELETE FROM tasks WHERE id = ?", (row[0],))              # затем саму задачу
        con.commit()                                        # сохраняем
    finally:
        con.close()                                         # базу закрываем всегда


def delete_periods_before(con, ts):
    """Удаляет завершённые периоды задач, которые начались раньше ts, и задачи, у которых не осталось периодов.
    Период, который идёт сейчас (ended_at пусто), не трогаем: задача продолжается.
    Цвет и комментарий задачи пропадают вместе с задачей, у которой не осталось времени."""
    ensure(con)                                             # таблицы на месте
    con.execute("DELETE FROM task_periods WHERE started_at < ? AND ended_at IS NOT NULL", (ts,))  # старые завершённые периоды
    con.execute("DELETE FROM tasks WHERE id NOT IN (SELECT task_id FROM task_periods)")          # задачи без времени
    con.commit()                                            # сохраняем


def span_stats(con, a, b):
    """Разбивка промежутка [a, b) на работу, простой и нет данных. Для подсказки на графике."""
    segs = reports.resolve_overlaps(                        # отрезки без перекрытий
        reports.clip(storage.segments_between(con, a, b), a, b))  # внутри промежутка
    work = sum(e - s for s, e, st, _ in segs if st == storage.WORK)   # работа
    idle = sum(e - s for s, e, st, _ in segs if st == storage.IDLE)   # простой
    total = b - a                                           # весь промежуток
    return {"total": total, "work": work, "idle": idle, "nodata": total - work - idle}


# ---------- правка сессий ----------

CLOCK_SLACK = 60                                            # поля даты показывают минуты: такой нахлёст подрезаем


def task_names(con):
    """Названия всех задач по алфавиту."""
    ensure(con)
    return [r[0] for r in con.execute("SELECT name FROM tasks ORDER BY name").fetchall()]


def update_period(pid, name, start_at, end_at):
    """Меняет задачу, начало и конец сессии. end_at=None — сессия ещё идёт.
    Сессии не должны пересекаться: одновременно идёт только одна задача."""
    name = name.strip()
    if not name:
        raise ValueError("Пустое название задачи")
    now = time.time()
    if start_at > now or (end_at is not None and end_at > now + CLOCK_SLACK):
        raise ValueError("Время сессии не может быть в будущем")
    if end_at is not None and end_at <= start_at:
        raise ValueError("Конец должен быть позже начала")
    con = storage.connect()
    try:
        ensure(con)
        row = con.execute("SELECT ended_at FROM task_periods WHERE id = ?", (pid,)).fetchone()
        if row is None:
            raise ValueError("Сессия не найдена")
        if (row[0] is None) != (end_at is None):
            raise ValueError("Сессия изменилась, откройте окно ещё раз")
        others = con.execute("SELECT started_at, ended_at FROM task_periods WHERE id != ?", (pid,)).fetchall()
        for s, e in others:
            e = now if e is None else e
            end = now if end_at is None else end_at
            if min(end, e) - max(start_at, s) <= 0:
                continue
            if s <= start_at and e - start_at < CLOCK_SLACK:        # чуть заехали на предыдущую
                start_at = e
            elif end_at is not None and s >= start_at and end_at - s < CLOCK_SLACK:  # или на следующую
                end_at = s
            else:
                when = time.strftime("%d.%m %H:%M", time.localtime(s))
                raise ValueError(f"Время пересекается с другой сессией (она началась {when})")
        con.execute("UPDATE task_periods SET task_id = ?, started_at = ?, ended_at = ? WHERE id = ?",
                    (_task_id(con, name), start_at, end_at, pid))
        con.commit()
    finally:
        con.close()


def delete_period(pid):
    """Удаляет одну сессию. Сама задача с цветом и комментарием остаётся."""
    con = storage.connect()
    try:
        ensure(con)
        con.execute("DELETE FROM task_periods WHERE id = ?", (pid,))
        con.commit()
    finally:
        con.close()


# ---------- забытая задача ----------

AWAY_SEC = 3600                                             # перерыв в работе, после которого спрашиваем


def long_break(con):
    """Если задача идёт, а в ней был перерыв не меньше часа и пользователь уже вернулся,
    возвращает (номер сессии, название, начало перерыва, конец перерыва), иначе None."""
    act = active(con)
    if act is None:
        return None
    pid, name, started = act
    last_end, found = started, None
    for s, e, state, _app in storage.segments_between(con, started, time.time()):
        if state != storage.WORK:
            continue
        if s - last_end >= AWAY_SEC:
            found = (pid, name, last_end, s)
        last_end = max(last_end, e)
    return found


def close_at_break(pid, left_at, back_at=None):
    """Завершает идущую сессию в момент ухода. Если передан back_at, задача продолжается с возвращения."""
    con = storage.connect()
    try:
        ensure(con)
        row = con.execute("SELECT task_id, started_at FROM task_periods WHERE id = ? AND ended_at IS NULL",
                          (pid,)).fetchone()
        if row is None:                                     # пока спрашивали, сессию уже завершили
            return
        task_id, started = row
        if left_at > started:
            con.execute("UPDATE task_periods SET ended_at = ? WHERE id = ?", (left_at, pid))
        else:                                               # до перерыва в сессии ничего не было
            con.execute("DELETE FROM task_periods WHERE id = ?", (pid,))
        if back_at is not None:
            con.execute("INSERT INTO task_periods (task_id, started_at) VALUES (?, ?)", (task_id, back_at))
        con.commit()
    finally:
        con.close()
