@echo off
setlocal
cd /d "%~dp0"
echo.
echo ==^> 1/5 Python check
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY (
  echo Python nai. Install koro: https://www.python.org/downloads/  -  install er somoy "Add python.exe to PATH" tick dao. Tarpor abar ei file chalao.
  pause
  exit /b 1
)
%PY% --version
if not exist ".venv\Scripts\python.exe" ( %PY% -m venv .venv )
if errorlevel 1 ( echo venv toiri hoyni & pause & exit /b 1 )

echo.
echo ==^> 2/5 Python packages (kichu minute lagbe)
".venv\Scripts\python.exe" -m pip install -q --upgrade pip
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 ( echo Package install fail & pause & exit /b 1 )

echo.
echo ==^> 3/5 Browser (Chromium)
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 echo Chromium install fail - pore abar try koro: .venv\Scripts\python.exe -m playwright install chromium

echo.
echo ==^> 4/5 Start script + auto-start at login
(
echo @echo off
echo cd /d "%~dp0"
echo set DREAMOS_HOST=127.0.0.1
echo ".venv\Scripts\python.exe" run.py
echo pause
) > start-windows.bat
schtasks /Create /SC ONLOGON /TN "DreamOS" /TR "\"%~dp0start-windows.bat\"" /F >nul 2>nul
if errorlevel 1 ( echo Auto-start set hoyni. Admin hishebe chalaole hobe. Manual start: start-windows.bat ) else ( echo Auto-start set: login korle DreamOS nijei chalu hobe. )

echo.
echo ==^> 5/5 Server chalu korchi
start "DreamOS server" /min "%~dp0start-windows.bat"
set "TRIES=0"
:waittoken
if exist "data\.token" goto gotoken
set /a TRIES+=1
if %TRIES% GTR 20 goto notoken
ping -n 2 127.0.0.1 >nul
goto waittoken
:notoken
echo Server start hoyni. start-windows.bat double click kore dekho error ki.
pause
exit /b 1
:gotoken
echo.
echo =======================================================
echo  DreamOS ready:  http://localhost:8000
set /p TOKEN=<"data\.token"
echo  ACCESS TOKEN :  %TOKEN%
echo  Laptop e eta shudhu ei PC theke khole (127.0.0.1). Phone theke dhukte hole start-windows.bat e DREAMOS_HOST=0.0.0.0 koro.
echo =======================================================
start "" http://localhost:8000
pause
