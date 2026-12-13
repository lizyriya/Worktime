"""
autostart.py — запуск WorkTime при входе в Windows через ярлык в папке автозапуска.
"""

import os                                                   # переменные окружения и пути
import subprocess                                           # запуск PowerShell для создания ярлыка
import sys                                                  # признак собранного exe и путь к Python
from pathlib import Path                                    # удобная работа с путями

LINK_NAME = "WorkTime.lnk"                                  # имя ярлыка в папке автозапуска


def _link_path():
    """Путь к ярлыку в папке автозапуска текущего пользователя."""
    return (Path(os.environ["APPDATA"]) / "Microsoft" / "Windows"
            / "Start Menu" / "Programs" / "Startup" / LINK_NAME)  # стандартная папка автозапуска


def is_enabled():
    """Истина, если ярлык автозапуска уже есть."""
    return _link_path().exists()                            # проверяем наличие файла


def _quote(text):
    """Экранирует одинарные кавычки для строки PowerShell."""
    return text.replace("'", "''")                          # в PowerShell кавычка внутри строки удваивается


def _target_and_args():
    """Что запускать при входе: собранный exe или pythonw со скриптом. Возвращает (программа, аргументы, папка)."""
    if getattr(sys, "frozen", False):                       # программа собрана в WorkTime.exe
        exe = sys.executable                                # сам exe
        return exe, "--tray", str(Path(exe).parent)         # запускаем в трее
    pyw = str(Path(sys.executable).with_name("pythonw.exe"))  # pythonw запускается без окна консоли
    script = os.path.abspath(sys.argv[0])                   # путь к main.py
    return pyw, f'"{script}" --tray', str(Path(script).parent)  # скрипт и аргумент для трея


def set_enabled(on):
    """Создаёт или удаляет ярлык автозапуска."""
    link = _link_path()                                     # путь к ярлыку
    if not on:                                              # автозапуск выключают
        if link.exists():                                   # если ярлык есть
            link.unlink()                                   # удаляем его
        return                                              # готово
    target, args, workdir = _target_and_args()              # что и как запускать
    link.parent.mkdir(parents=True, exist_ok=True)          # папка автозапуска должна существовать
    script = (
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{_quote(str(link))}');"  # объект ярлыка
        f"$s.TargetPath = '{_quote(target)}';"              # программа
        f"$s.Arguments = '{_quote(args)}';"                 # аргументы
        f"$s.WorkingDirectory = '{_quote(workdir)}';"       # рабочая папка
        "$s.Save();"                                        # сохраняем ярлык на диск
    )
    subprocess.run(                                         # запускаем PowerShell с нашей командой
        ["powershell", "-NoProfile", "-Command", script],   # без профиля, с командой
        check=True,                                         # ошибка PowerShell станет исключением
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # без мигающего окна PowerShell
    )


def current_target():
    """Программа, на которую сейчас указывает ярлык автозапуска. Пусто, если ярлыка нет."""
    script = f"(New-Object -ComObject WScript.Shell).CreateShortcut('{_quote(str(_link_path()))}').TargetPath"
    out = subprocess.run(                                   # читаем цель ярлыка через PowerShell
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True, text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return out.stdout.strip()                               # путь без пробелов по краям


def ensure_current():
    """Если ярлык указывает на другую программу (например, папку переместили), пересоздаёт его. Возвращает описание."""
    if not is_enabled():                                    # автозапуск выключен
        return "выключен"
    target, _args, _workdir = _target_and_args()            # что должно запускаться сейчас
    if current_target().lower() != target.lower():          # ярлык устарел
        set_enabled(True)                                   # пересоздаём ярлык на текущую программу
        return f"ярлык обновлён, теперь запускает {target}"
    return "включён, путь верный"

