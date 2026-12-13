"""
reports.py — подготовка данных для интерфейса. Файл только читает базу и ничего не пишет.
Три состояния: работа, простой и нет данных (сон, выключение). Нет данных не входит ни в работу, ни в простой.
"""

from collections import defaultdict                         # словарь, где новый ключ сразу получает 0
from datetime import date, datetime, time, timedelta        # даты, время и разница во времени

import storage                                              # база и вспомогательные функции времени
from storage import WORK, IDLE, NODATA                      # три состояния

SHORT_SEC = 15                                              # переключения короче этого относим к предыдущей программе
MIN_APP_SEC = 60                                            # программы короче минуты не показываем в списках


def day_bounds(day):
    """Возвращает (начало, конец) календарного дня в unix-времени по местным часам."""
    start = datetime.combine(day, time.min).timestamp()     # 00:00 дня
    end = datetime.combine(day + timedelta(days=1), time.min).timestamp()  # 00:00 следующего дня
    return start, end                                       # границы дня


def clip(segments, a, b):
    """Обрезает отрезки по промежутку [a, b) и выбрасывает пустые."""
    out = []                                                # результат
    for s, e, st, app in segments:                          # каждый отрезок
        s2, e2 = max(s, a), min(e, b)                       # новые границы
        if e2 > s2:                                         # что-то осталось
            out.append((s2, e2, st, app))                   # добавляем
    return out                                              # список обрезанных отрезков


def resolve_overlaps(segments):
    """Убирает перекрытия: более ранний отрезок обрезается по началу следующего."""
    ordered = sorted(segments, key=lambda x: (x[0], x[1]))  # по началу, при равенстве по концу
    out = []                                                # результат
    for i, (s, e, st, app) in enumerate(ordered):           # каждый отрезок с номером
        if i + 1 < len(ordered):                            # есть следующий
            nxt_start = ordered[i + 1][0]                   # его начало
            if nxt_start < e:                               # следующий начинается раньше конца этого
                e = nxt_start                               # обрезаем этот по его началу
        if e > s:                                           # после обрезки не пустой
            out.append((s, e, st, app))                     # добавляем
    return out                                              # список без перекрытий


def smooth(segments, short_sec=SHORT_SEC):
    """Короткие куски работы после работы относим к предыдущей программе, одинаковые соседние склеиваем."""
    out = []                                                # результат
    for s, e, st, app in segments:                          # по порядку времени
        if (st == WORK and out and out[-1][2] == WORK       # текущий кусок — работа, и перед ним работа
                and e - s < short_sec and out[-1][1] == s): # кусок короче порога и идёт сразу за предыдущим
            s0, _, st0, app0 = out[-1]                      # параметры предыдущего
            out[-1] = (s0, e, st0, app0)                    # удлиняем предыдущий
            continue                                        # короткий кусок поглощён
        if out and out[-1][2] == st and out[-1][3] == app and out[-1][1] == s:  # то же состояние и программа без разрыва
            s0, _, st0, app0 = out[-1]                      # параметры предыдущего
            out[-1] = (s0, e, st0, app0)                    # склеиваем
        else:                                               # иначе новый отрезок
            out.append((s, e, st, app))                     # добавляем
    return out                                              # сглаженный список


def day_segments(con, day):
    """Отрезки дня для графика: без перекрытий, обрезаны по границам дня, сглажены по текущему порогу."""
    a, b = day_bounds(day)                                  # границы дня
    raw = clip(storage.segments_between(con, a, b), a, b)   # отрезки из базы, обрезанные по дню
    return smooth(resolve_overlaps(raw), storage.get_short_switch(con))  # без перекрытий и сглаженные


def day_summary(con, day):
    """Сводка дня: работа, простой, нет данных, первый и последний вход, время по программам."""
    segs = day_segments(con, day)                           # отрезки дня
    work = [x for x in segs if x[2] == WORK]                # рабочие отрезки по порядку
    work_sec = sum(e - s for s, e, _, _ in work)            # работа, секунд
    idle_sec = sum(e - s for s, e, st, _ in segs if st == IDLE)      # простой, секунд
    nodata_sec = sum(e - s for s, e, st, _ in segs if st == NODATA)  # нет данных, секунд
    by_app = defaultdict(float)                             # программа -> секунды работы
    for s, e, _, app in work:                               # рабочие отрезки
        by_app[app] += e - s                                # время программе
    apps = sorted(((app, sec) for app, sec in by_app.items() if sec >= MIN_APP_SEC),  # короткие скрываем
                  key=lambda x: x[1], reverse=True)         # от самой долгой к самой короткой
    return {
        "work_sec": work_sec,                               # работа
        "idle_sec": idle_sec,                               # простой
        "nodata_sec": nodata_sec,                           # нет данных
        "first": work[0][0] if work else None,              # первый рабочий отрезок
        "last": work[-1][1] if work else None,              # конец последнего рабочего отрезка
        "apps": apps,                                       # программы и время
    }


def hours_between(con, d_from, d_to):
    """Словарь {дата: секунды работы} за промежуток дат [d_from, d_to). Дни без работы не попадают."""
    a = datetime.combine(d_from, time.min).timestamp()      # начало первой даты
    b = datetime.combine(d_to, time.min).timestamp()        # начало даты, которая уже не входит
    result = defaultdict(float)                             # дата -> секунды работы
    segs = resolve_overlaps(clip(storage.segments_between(con, a, b), a, b))  # без перекрытий и за промежуток
    for s, e, st, _ in segs:                                # каждый отрезок
        if st != WORK:                                      # простой и нет данных в часы не входят
            continue                                        # пропускаем
        result[storage.local_day(s)] += e - s               # день берём по началу отрезка
    return dict(result)                                     # обычный словарь


def hours_by_day(con, year, month):
    """Часы работы по дням одного месяца."""
    first = date(year, month, 1)                            # первое число месяца
    next_first = date(year + (month == 12), month % 12 + 1, 1)  # первое число следующего месяца
    return hours_between(con, first, next_first)            # за весь месяц


def week_total(con, monday):
    """Суммарные секунды работы за неделю, начиная с понедельника monday."""
    days = hours_between(con, monday, monday + timedelta(days=7))  # часы по дням недели
    return sum(days.values())                               # складываем


def week_stats(con, monday):
    """Работа за неделю: (секунды всего, число дней с работой)."""
    days = hours_between(con, monday, monday + timedelta(days=7))  # часы по дням недели
    return sum(days.values()), len(days)                    # итог и число рабочих дней


def fmt_hm(seconds):
    """Секунды в строку вида '7 ч 32 мин'."""
    total_min = int(round(seconds / 60))                    # в минуты с округлением
    h, m = divmod(total_min, 60)                            # часы и остаток
    if h == 0:                                              # меньше часа
        return f"{m} мин"                                   # только минуты
    return f"{h} ч {m:02d} мин"                             # часы и минуты


def fmt_clock(ts):
    """Unix-время в строку ЧЧ:ММ по местным часам, или '—'."""
    if ts is None:                                          # момента нет
        return "—"                                          # прочерк
    return datetime.fromtimestamp(ts).strftime("%H:%M")     # часы и минуты


def fmt_limit(seconds):
    """Порог простоя для показа: '2 мин' или '90 с'."""
    seconds = int(seconds)                                  # целое число
    if seconds % 60 == 0:                                   # ровно минуты
        return f"{seconds // 60} мин"                       # минуты
    return f"{seconds} с"                                   # секунды


def threshold_line(con, day):
    """Строка про порог простоя за день. Если порог менялся внутри дня, перечисляет изменения."""
    a, b = day_bounds(day)                                  # границы дня
    start = storage.get_idle_limit(con, a)                  # порог в начале дня, секунды
    changes = list(storage.idle_limit_changes(con, a, b))   # изменения внутри дня: (время, секунды)
    if not changes:                                         # порог не менялся
        return "Порог бездействия: " + fmt_limit(start)
    ts, sec = changes[-1]                                   # последнее изменение за день
    before = changes[-2][1] if len(changes) > 1 else start  # порог до него
    return (f"Порог бездействия: {fmt_limit(sec)} "
            f"(с {fmt_clock(ts)}, раньше {fmt_limit(before)})")


def period_summary(con, d_from, d_to):
    """Сводка за период: работа, простой, нет данных и время по программам."""
    by_app = defaultdict(float)                             # программа -> секунды работы
    work_sec = 0.0                                          # всего работы
    idle_sec = 0.0                                          # всего простоя
    nodata_sec = 0.0                                        # всего нет данных
    day = d_from                                            # первый день периода
    while day <= d_to:                                      # по дням
        for s, e, st, app in day_segments(con, day):        # отрезки дня
            if st == WORK:                                  # работа
                by_app[app] += e - s                        # время программе
                work_sec += e - s                           # общая работа
            elif st == IDLE:                                # простой
                idle_sec += e - s                           # общий простой
            else:                                           # нет данных
                nodata_sec += e - s                         # общее время без данных
        day += timedelta(days=1)                            # следующий день
    apps = sorted(((app, sec) for app, sec in by_app.items() if sec >= MIN_APP_SEC),  # короткие скрываем
                  key=lambda x: x[1], reverse=True)         # от большего к меньшему
    return {"work_sec": work_sec, "idle_sec": idle_sec, "nodata_sec": nodata_sec, "apps": apps}