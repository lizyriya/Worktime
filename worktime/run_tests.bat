@echo off
rem run_tests.bat — запускает все тесты подряд и показывает итог. Двойной клик или вызов из build.bat с аргументом nopause.
chcp 65001 > nul
cd /d "%~dp0"
set FAILED=0
for %%T in (test_logic test_pause test_reports test_smooth test_settings test_accuracy test_overlap test_task_bars test_tasks_manage test_export test_week_stats test_smoke_ui test_breakdown test_recent test_fixes test_db_queries test_retention test_tooltips) do (
  echo === %%T ===
  py tests\%%T.py || set FAILED=1
)
echo.
if %FAILED%==0 (echo ВСЕ ТЕСТЫ ПРОШЛИ) else (echo ЕСТЬ ОШИБКИ, посмотрите вывод выше)
if not "%~1"=="nopause" pause
exit /b %FAILED%
