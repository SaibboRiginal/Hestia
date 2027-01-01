@echo off
rem Takes the Atlas of this PC off the start of Windows, the firewall and the link (double click). See link.py.
setlocal
set PYTHONUTF8=1
cd /d "%~dp0"
set RUN=python
where py >nul 2>nul && set RUN=py -3.12
if exist "..\python\python.exe" set RUN="..\python\python.exe"
%RUN% link.py --remove
pause
