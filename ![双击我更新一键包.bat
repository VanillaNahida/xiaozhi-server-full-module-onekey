@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul

set "PYTHON_PATH=%~dp0runtime\conda_env\python.exe"
title 小智AI服务端一键包更新脚本
"%PYTHON_PATH%" ".\scripts\update_onekey_pack.py"
echo 更新成功后，请运行「一键迁移到桌面版.bat」。
pause