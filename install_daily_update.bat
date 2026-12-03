@echo off
REM Registers a Windows scheduled task that updates PhD openings every day at 09:00.
REM Remove it later with:  schtasks /Delete /TN "PhD Finder daily update" /F
schtasks /Create /SC DAILY /ST 09:00 /TN "PhD Finder daily update" /TR "\"%~dp0update_now.bat\"" /F
pause
