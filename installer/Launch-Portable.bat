@echo off
setlocal
set "APP_DIR=%~dp0"
set "SAM_DATA_DIR=%LOCALAPPDATA%\SAM Preparation"
if not defined LOCALAPPDATA set "SAM_DATA_DIR=%USERPROFILE%\AppData\Local\SAM Preparation"
if not exist "%SAM_DATA_DIR%" mkdir "%SAM_DATA_DIR%" >nul 2>&1
if not exist "%APP_DIR%SAM Preparation.exe" (
    echo SAM Preparation.exe was not found next to this launcher.
    echo Extract the complete portable ZIP before running it.
    pause
    exit /b 1
)
start "" /D "%APP_DIR%" "%APP_DIR%SAM Preparation.exe"
endlocal
