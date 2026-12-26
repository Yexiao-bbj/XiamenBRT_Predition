@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (py server.py --open %* & goto :end)
where python >nul 2>nul
if %errorlevel%==0 (python server.py --open %* & goto :end)
echo 未找到 Python 3，请先安装 https://www.python.org/downloads/ 并勾选 Add Python to PATH
:end
pause
