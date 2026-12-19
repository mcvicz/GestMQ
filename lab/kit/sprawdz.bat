@echo off
rem Sprawdza ten komputer przed zajeciami: Python, folder, siec, broker MQTT.
rem Raport zostaje w folderze (raport-KOMPUTER.txt) i idzie na serwer.
cd /d "%~dp0"
echo "%~dp0" | findstr /i /l /c:".zip" >nul && (
  echo.
  echo Ten folder jest jeszcze w pliku zip. Zamknijcie okno, kliknijcie zip prawym
  echo przyciskiem, wybierzcie "Wyodrebnij wszystkie" i uruchomcie plik z nowego folderu.
  echo.
  pause
  exit /b 1
)
set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
%PY% sprawdz.py %*
pause
