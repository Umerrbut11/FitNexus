@echo off
rem Daily database backup (checklist 2027-01-02). Windows Task Scheduler runs this (README, "Automatic backups").
rem Needs Docker Desktop running with the FitNexus db container up. Keeps the newest 14 dumps in backups\.
cd /d "%~dp0.." || exit /b 1
if not exist "backups" mkdir "backups"
".venv\Scripts\python.exe" scripts\backup_db.py %* >> "backups\backup.log" 2>&1
exit /b %errorlevel%
