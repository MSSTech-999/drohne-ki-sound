@echo off
cd /d "%~dp0"
echo Installiere die benoetigten Pakete (einmalig, braucht Internet) ...
python -m pip install -r requirements.txt
pause
