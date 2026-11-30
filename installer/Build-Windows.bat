@echo off
setlocal
set "PROJECT_DIR=%~dp0.."
set "PYTHON=%PROJECT_DIR%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo Project virtual environment was not found: "%PYTHON%"
    echo Create .venv and install requirements.txt first.
    pause
    exit /b 1
)
"%PYTHON%" "%PROJECT_DIR%\build_windows.py" %*
set "BUILD_EXIT=%ERRORLEVEL%"
if not "%BUILD_EXIT%"=="0" (
    echo.
    echo Build ended with exit code %BUILD_EXIT%.
    echo Exit code 2 means the app and portable ZIP succeeded but Inno Setup was unavailable.
    pause
)
exit /b %BUILD_EXIT%
