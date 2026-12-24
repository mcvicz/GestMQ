@echo off
rem Podglad ruchu MQTT. Pyta o topic; adres serwera jest juz wpisany w podglad.py.
cd /d "%~dp0"
set "TEMAT="
echo Przyklady: gestmq/+/result   gestmq/lab/#   gestmq/led/cmd
set /p TEMAT="Topic (Enter = wszystko): "
if not defined TEMAT set "TEMAT=gestmq/#"
set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
%PY% podglad.py - "%TEMAT%"
pause
