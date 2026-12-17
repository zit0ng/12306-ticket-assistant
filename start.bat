@echo off
chcp 65001 >nul
cd /d "%~dp0"
python 12306_grab.py --config config.json
echo.
pause
