@echo off
cd /d "%~dp0"
REM Quelle 1 = meist die Capture-Karte, 640 = grössere Eingangsgrösse fuer kleine Personen
python main.py --quelle 1 --bildgroesse 640
pause
