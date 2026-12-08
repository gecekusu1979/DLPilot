@echo off
rem DLPilot arayuzunu baslatir; tarayicida acilista intro oynar (kapatmak: set DLPILOT_INTRO=0).
cd /d "%~dp0"
"%USERPROFILE%\.venvs\dlpilot\Scripts\streamlit.exe" run src\dlpilot\ui\app.py
