@echo off
rem Przyklad do zadania 3 (palec wskazujacy). Bez serwera pokazuje nagrane dlonie.
cd /d "%~dp0"
set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
%PY% przyklad.py %*
pause
