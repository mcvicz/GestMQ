@echo off
rem Podglad ruchu MQTT. Adres serwera jako argument albo wpisany ponizej.
cd /d "%~dp0"
set /p SERWER="Adres serwera (z projektora): "
set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
%PY% podglad.py %SERWER%
pause
