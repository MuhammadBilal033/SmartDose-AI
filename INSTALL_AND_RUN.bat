@echo off
cd /d "%~dp0"
echo SmartDose AI - install, train and run
py -3.11 --version
if errorlevel 1 goto fail
py -3.11 -m pip install -r requirements.txt
if errorlevel 1 goto fail
py -3.11 train_model.py
if errorlevel 1 goto fail
echo Open http://127.0.0.1:5000 in Chrome or Edge.
py -3.11 app.py
pause
exit /b
:fail
echo Setup failed. Check the above message and README.md.
pause
exit /b 1
