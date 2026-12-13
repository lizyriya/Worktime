"""
applog.py — журнал событий программы в файле worktime.log в папке данных.
Пишет запуски, остановки, ошибки сборщика и необработанные исключения.
"""

import logging                                              # стандартный журнал Python
import logging.handlers                                     # ротация файла журнала
import sys                                                  # перехват необработанных ошибок

import storage                                              # папка данных


def setup():
    """Настраивает журнал и возвращает его. Вызывается один раз при запуске."""
    logger = logging.getLogger("worktime")                  # общий журнал программы
    logger.setLevel(logging.INFO)                           # записываем INFO и более серьёзное
    handler = logging.handlers.RotatingFileHandler(         # пишем в файл с ротацией
        storage.data_dir() / "worktime.log",                # файл в папке данных
        maxBytes=1_000_000,                                 # при достижении примерно 1 МБ файл переименовывается
        backupCount=3,                                      # храним до трёх старых файлов журнала
        encoding="utf-8",                                   # кириллица
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))  # формат строки
    logger.addHandler(handler)                              # подключаем обработчик

    def on_uncaught(exc_type, exc, tb):
        """Записывает необработанное исключение главного потока до того, как программа закроется."""
        logger.critical("Необработанная ошибка", exc_info=(exc_type, exc, tb))  # со стеком вызовов
        sys.__excepthook__(exc_type, exc, tb)               # и в консоль, если программа запущена из терминала
    sys.excepthook = on_uncaught                            # подменяем обработчик ошибок

    return logger                                           # возвращаем журнал
