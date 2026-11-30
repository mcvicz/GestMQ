@echo off
rem Uruchamia program grupy (main.py). Python: najpierw z folderu python\
rem (zestaw dla Windows), potem "py", na koncu "python".
cd /d "%~dp0"
set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
%PY% main.py %*
pause
