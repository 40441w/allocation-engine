@echo off
REM Thin cmd.exe wrapper around start.ps1.
REM Usage:   start.bat            (SQLite, no Docker)
REM         start.bat -Mysql     (Docker MySQL)
REM         start.bat -Retrain   (force rebuild)
powershell -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
