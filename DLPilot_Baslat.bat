@echo off
rem DLPilot arayuzunu baslatir; tarayicida acilista intro oynar (kapatmak: set DLPILOT_INTRO=0).
cd /d "%~dp0"
rem Bu klasordeki kod kullanilsin (sanal ortamdaki kurulum eski klasoru gosterebilir).
set "PYTHONPATH=%~dp0src"
"%USERPROFILE%\.venvs\dlpilot\Scripts\streamlit.exe" run src\dlpilot\ui\app.py
