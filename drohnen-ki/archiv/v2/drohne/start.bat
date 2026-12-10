@echo off
cd /d "%~dp0"
REM Quelle 1 = meist die Capture-Karte (0 = eingebaute Laptop-Kamera)
python main.py --quelle 1
pause
