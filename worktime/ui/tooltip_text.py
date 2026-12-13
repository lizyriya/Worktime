"""
ui/tooltip_text.py — тексты подсказок для графика дня и полос. Здесь нет Qt, поэтому тексты проверяются тестами.
Все тексты экранируются: название задачи или программы с символами < > & не должно читаться как HTML.
"""

import html                                                 # экранирование символов для HTML
from bisect import bisect_right                             # быстрый поиск по отсортированным началам

import reports                                              # форматирование времени
from app_names import pretty_name                           # понятные названия программ
from storage import WORK, IDLE, NODATA                      # три состояния

STATE_NAMES = {WORK: "работа", IDLE: "бездействие", NODATA: "нет данных"}  # название состояния в подсказке


def escape(text):
    """Готовит текст для подсказки: символы < > & не становятся тегами, переводы строк — в <br>.
    Результат всегда оборачивается в <html>: иначе Qt может принять текст без тегов за простой и показать &amp; как есть."""
    body = html.escape(str(text), quote=False).replace("\n", "<br>")
    return f"<html>{body}</html>"


def find_index(starts, items, ts):
    """Номер элемента, в котором лежит момент ts, или None.
    starts — начала элементов по порядку, items — кортежи (начало, конец, ...), без перекрытий."""
    i = bisect_right(starts, ts) - 1                        # последний элемент, который начинается не позже ts
    if i >= 0 and items[i][0] <= ts < items[i][1]:          # момент действительно внутри него
        return i
    return None


def segment_text(seg, day_end):
    """Подсказка над отрезком графика: время, состояние, программа и длительность."""
    s, e, st, app = seg                                     # начало, конец, состояние, программа
    end_txt = "24:00" if e >= day_end else reports.fmt_clock(e)
    lines = [f"{reports.fmt_clock(s)}–{end_txt}: {STATE_NAMES.get(st, 'нет данных')}"]
    if st == WORK and app:                                  # у работы показываем программу
        lines[0] += f", {pretty_name(app)}"
    lines.append(f"Длительность: {reports.fmt_hm(e - s)}")
    return escape("\n".join(lines))


def bar_text(bar, stat, day_end):
    """Подсказка над полосой задачи: название, интервал и разбивка по состояниям.
    stat — словарь с ключами work, idle, nodata или None, если статистики нет."""
    s, e, name, _color = bar                                # интервал полосы, название, цвет
    end_txt = "24:00" if e >= day_end else reports.fmt_clock(e)
    lines = [f"Задача: {name}",
             f"с {reports.fmt_clock(s)} до {end_txt}, всего {reports.fmt_hm(e - s)}"]
    if stat is not None:                                    # статистика есть — добавляем разбивку
        lines += [f"Работа: {reports.fmt_hm(stat['work'])}",
                  f"Бездействие: {reports.fmt_hm(stat['idle'])}",
                  f"Нет данных: {reports.fmt_hm(stat['nodata'])}"]
    return escape("\n".join(lines))


def strip_text(name, seconds, total):
    """Подсказка полосы долей: название, время и процент куска. Пусто, если полоса пуста."""
    if total <= 0:                                          # полоса пуста
        return ""
    return escape(f"{name}: {reports.fmt_hm(seconds)} ({seconds / total * 100:.0f}%)")
