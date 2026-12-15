@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
set "PYTHONHOME="
set "PYTHONPATH="
set "PY=runtime\conda_env\python.exe"
set "TOOL=scripts\migrate_desktop.py"
if not exist "%PY%" goto missing
if not exist "%TOOL%" goto missing
"%PY%" -I -B -X utf8 "%TOOL%" prepare
if not "%errorlevel%"=="0" goto fail
rem Parse the entire block before the worker moves this BAT into backup.
(
    ".xz-migrate\worker\python.exe" -I -B -X utf8 "%TOOL%" migrate || (
        if exist "%PY%" "%PY%" -I -S -B -c "import shutil; shutil.rmtree('.xz-migrate/worker',ignore_errors=True)"
        rd .xz-migrate 2>nul
        pause
        exit /b 1
    )
    "%PY%" -I -S -B -c "import shutil; shutil.rmtree('.xz-migrate/worker',ignore_errors=True)"
    rd .xz-migrate 2>nul
    Start.bat
)
:missing
echo Please extract the migration files to the old package root.
:fail
pause
exit /b 1
