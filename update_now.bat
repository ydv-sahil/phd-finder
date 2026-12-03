@echo off
REM Collects the latest AI PhD openings once (used by the daily scheduled task).
cd /d "%~dp0"
python scraper.py >> update_log.txt 2>&1
