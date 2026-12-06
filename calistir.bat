@echo off
REM Cift tikla: kaynaklari tarar ve panoyu tarayicida acar (bilgisayarda yerel kullanim).
cd /d %~dp0
set PYTHONUTF8=1
python -m radar --open
if errorlevel 1 pause
