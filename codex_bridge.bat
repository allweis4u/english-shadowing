@echo off
chcp 65001 >nul
title Codex bridge (port 8771)
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (set PY=.venv\Scripts\python.exe) else (set PY=python)
%PY% app\codex_bridge.py 8771
pause
