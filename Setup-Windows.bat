@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m unittest discover -s tests -v
if errorlevel 1 goto fail
echo Setup complete. Double-click Check-Streams.bat, Test-Discord.bat, then Start-Glaze-Wanderer.bat.
pause
exit /b 0
:fail
echo Setup failed. Install Python 3.12 and try again.
pause
exit /b 1
