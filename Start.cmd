@echo off
cd /d "%~dp0"
echo BeaconDesk - close this window to stop scanning.
python monitor.py
pause
