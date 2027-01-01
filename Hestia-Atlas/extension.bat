@echo off
rem Opens what is needed to add the extension to Edge, once (double click). See hestia-atlas.md.
echo.
echo   In the Edge page that opens:
echo   1. switch on "Developer mode" (Modalita sviluppatore)
echo   2. press "Load unpacked" (Carica decompressa) and choose the folder that opens too:
echo      %~dp0extension
echo.
start "" msedge "edge://extensions/"
explorer "%~dp0extension"
pause
