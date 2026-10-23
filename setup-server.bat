@echo off
REM Run ONCE as Administrator on the server PC: auto-start DreamOS at login + never sleep.
cd /d %~dp0
schtasks /Create /SC ONLOGON /TN "DreamOS" /TR "\"%~dp0start.bat\"" /RL HIGHEST /F
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /change monitor-timeout-ac 30
echo.
echo Done: DreamOS will start at login; PC will not sleep on AC power.
echo Tip: set Windows to auto-login (netplwiz) so it comes back after a power cut.
pause
