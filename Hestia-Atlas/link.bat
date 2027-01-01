@echo off
rem Links only the Atlas of this PC to a central home (double click). See link.py.
setlocal
set PYTHONUTF8=1
cd /d "%~dp0"
set CENTRAL=%~1
if "%CENTRAL%"=="" set CENTRAL=hestia.local
set RUN=python
where py >nul 2>nul && set RUN=py -3.12
%RUN% link.py %CENTRAL%
pause
