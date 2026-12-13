"""
app_names.py — понятные названия программ для отчётов.
В базе по-прежнему хранятся имена exe-файлов, меняется только отображение.
Чтобы добавить программу, допишите строку в словарь APP_NAMES.
"""

APP_NAMES = {                                               # соответствие: имя exe (в нижнем регистре) -> название
    "chrome.exe": "Google Chrome",                          # браузер Chrome
    "msedge.exe": "Microsoft Edge",                         # браузер Edge
    "firefox.exe": "Firefox",                               # браузер Firefox
    "winword.exe": "Word",                                  # Microsoft Word
    "excel.exe": "Excel",                                   # Microsoft Excel
    "powerpnt.exe": "PowerPoint",                           # Microsoft PowerPoint
    "outlook.exe": "Outlook",                               # почта Outlook
    "onenote.exe": "OneNote",                               # OneNote
    "code.exe": "VS Code",                                  # Visual Studio Code
    "pycharm64.exe": "PyCharm",                             # PyCharm
    "explorer.exe": "Проводник",                            # Проводник Windows
    "notepad.exe": "Блокнот",                               # Блокнот
    "windowsterminal.exe": "Терминал Windows",              # Windows Terminal
    "powershell.exe": "PowerShell",                         # PowerShell
    "snippingtool.exe": "Ножницы",                          # Инструмент «Ножницы» Windows
    "cmd.exe": "Командная строка",                          # cmd
    "python.exe": "Python",                                 # Python
    "pythonw.exe": "Python",                                # Python без консоли
    "telegram.exe": "Telegram",                             # Telegram
    "teams.exe": "Microsoft Teams",                         # Teams
    "slack.exe": "Slack",                                   # Slack
    "zoom.exe": "Zoom",                                     # Zoom
    "figma.exe": "Figma",                                   # Figma
    "acrobat.exe": "Adobe Acrobat",                         # Acrobat
}


def pretty_name(exe):
    """Возвращает понятное название программы или само имя файла, если его нет в словаре."""
    if not exe or exe == "неизвестно":                      # программу не удалось определить
        return "Не удалось определить программу"            # понятный текст вместо «неизвестно»
    name = APP_NAMES.get(exe.lower())                       # ищем в словаре без учёта регистра
    if name is None and exe.lower().endswith(".exe"):       # без словаря показываем имя без «.exe»
        name = exe[:-4]
    return name if name is not None else exe