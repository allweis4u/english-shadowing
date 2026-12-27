@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo 第一次執行，正在安裝 Python 套件，約需幾分鐘...
  python -m venv .venv || goto :err
  .venv\Scripts\python -m pip install -q faster-whisper opencc-python-reimplemented kokoro-onnx soundfile || goto :err
)
start "" http://127.0.0.1:8770
.venv\Scripts\python app\server.py 8770
pause
exit /b
:err
echo 安裝失敗，請確認已安裝 Python 3.10 以上版本。
pause
