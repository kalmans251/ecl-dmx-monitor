@echo off
cd /d "%~dp0"
rem Legacy launcher now opens the integrated monitoring server only.
python server.py %*
pause
