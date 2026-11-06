@echo off
setlocal
cd /d "%~dp0"
title Discord Streaming Badge Farmer Pro

python --version >nul 2>&1
if %errorlevel% neq 0 (
    py --version >nul 2>&1
    if %errorlevel% equ 0 (
        py main.py
        if %errorlevel% neq 0 pause
        exit /b
    )
    echo [ERROR] Python is not installed or not added to PATH.
    echo Please install Python from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation.
    pause
    exit /b
)

python main.py
if %errorlevel% neq 0 (
    pause
)
