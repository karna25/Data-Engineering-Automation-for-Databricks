@echo off
rem Starts the Data Engineering Automation for Databricks: loads .env (creates it from .env.example only if missing),
rem installs missing packages on first run, then launches the FastAPI backend and the React frontend.
rem Options are passed through, for example:  START_POC.cmd --setup-secrets   or   START_POC.cmd --check
setlocal EnableExtensions
title Data Engineering Automation for Databricks
cd /d "%~dp0"

set "PYEXE="
set "PYARGS="
if exist "%~dp0.venv\Scripts\python.exe" set "PYEXE=%~dp0.venv\Scripts\python.exe"
if not defined PYEXE (
  where py >nul 2>nul
  if not errorlevel 1 (
    set "PYEXE=py"
    set "PYARGS=-3"
  )
)
if not defined PYEXE (
  where python >nul 2>nul
  if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE (
  echo [start] ERROR: Python 3.11 or newer was not found.
  echo [start] Install it from https://www.python.org/downloads/ and double-click START_POC.cmd again.
  pause
  exit /b 1
)

"%PYEXE%" %PYARGS% "%~dp0scripts\start_poc.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo [start] START_POC stopped with exit code %RC%. Read the messages above.
  pause
)
endlocal & exit /b %RC%
