@echo off
rem Atlas by hand (the installer already starts it with Windows). Log: data\atlas.log
setlocal
cd /d "%~dp0"
py -3.12 host.py 2>nul && exit /b 0
python host.py
