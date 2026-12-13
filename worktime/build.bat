@echo off
rem build.bat — сначала запускает тесты, потом собирает WorkTime.exe из main.py. Запуск двойным кликом из папки проекта.
chcp 65001 > nul
cd /d "%~dp0"
call run_tests.bat nopause
if errorlevel 1 (
  echo.
  echo Сборка отменена: тесты не прошли.
  pause
  exit /b 1
)
if exist assets\worktime.ico (set EXTRA=--icon assets\worktime.ico --add-data "assets;assets") else (set EXTRA=)
py -m PyInstaller --noconsole --onefile --name WorkTime %EXTRA% main.py
if errorlevel 1 (
  echo.
  echo Сборка не удалась.
  pause
  exit /b 1
)
rem проверка собранного файла: программа должна загрузиться и завершиться с кодом 0
dist\WorkTime.exe --selfcheck
if errorlevel 1 (
  echo.
  echo Собранная программа не запускается. Сборка отменена.
  pause
  exit /b 1
)
echo.
echo Готово: файл dist\WorkTime.exe, самопроверка пройдена
pause
