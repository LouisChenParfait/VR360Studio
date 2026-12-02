@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
set "VR360_ROOT=%~dp0"
set "VR360_VENV=%VR360_ROOT%.venv"
set "VR360_VENV_PYTHON=%VR360_VENV%\Scripts\python.exe"
set "VR360_PYTHON="
set "VR360_NO_PAUSE="
if /i "%~1"=="--no-pause" set "VR360_NO_PAUSE=1"

echo VR360 Studio - source environment setup
echo.

rem Do not trust launcher registrations: verify that each interpreter runs.
py -3.12 -c "import sys, venv, tkinter; assert sys.maxsize > 2**32; assert sys.version_info[:2] == (3, 12)" >nul 2>&1
if not errorlevel 1 set "VR360_PYTHON=py -3.12"
if not defined VR360_PYTHON (
    py -3.13 -c "import sys, venv, tkinter; assert sys.maxsize > 2**32; assert sys.version_info[:2] == (3, 13)" >nul 2>&1
    if not errorlevel 1 set "VR360_PYTHON=py -3.13"
)
if not defined VR360_PYTHON (
    py -3.14 -c "import sys, venv, tkinter; assert sys.maxsize > 2**32; assert sys.version_info[:2] == (3, 14)" >nul 2>&1
    if not errorlevel 1 set "VR360_PYTHON=py -3.14"
)
if not defined VR360_PYTHON (
    python -c "import sys, venv, tkinter; assert sys.maxsize > 2**32; assert (3, 12) <= sys.version_info[:2] <= (3, 14)" >nul 2>&1
    if not errorlevel 1 set "VR360_PYTHON=python"
)
if not defined VR360_PYTHON (
    py -c "import sys, venv, tkinter; assert sys.maxsize > 2**32; assert (3, 12) <= sys.version_info[:2] <= (3, 14)" >nul 2>&1
    if not errorlevel 1 set "VR360_PYTHON=py"
)

if not defined VR360_PYTHON (
    echo [ERROR] No working 64-bit Python 3.12, 3.13, or 3.14 was found.
    echo The registered Python installation may have been moved or damaged.
    echo Install or repair Python from https://www.python.org/downloads/windows/
    echo Include the Python launcher, venv, and Tkinter components, then retry.
    goto :fail
)

echo Using interpreter command: %VR360_PYTHON%
%VR360_PYTHON% --version
if errorlevel 1 goto :python_fail

echo Creating or repairing the dedicated environment...
%VR360_PYTHON% -m venv --clear "%VR360_VENV%"
if errorlevel 1 goto :venv_fail
if not exist "%VR360_VENV_PYTHON%" goto :venv_fail
"%VR360_VENV_PYTHON%" -c "import sys, venv, tkinter; print('Environment Python:', sys.executable)"
if errorlevel 1 goto :venv_fail

echo Installing runtime dependencies...
"%VR360_VENV_PYTHON%" -m pip install --disable-pip-version-check -r "%VR360_ROOT%requirements.txt"
if errorlevel 1 goto :dependency_fail
"%VR360_VENV_PYTHON%" -c "import numpy, scipy, PIL, cv2; print('Runtime dependencies verified.')"
if errorlevel 1 goto :dependency_fail

echo.
echo Setup completed successfully.
echo Run VR360 Studio with run_windows.bat or its Chinese shortcut.
if not defined VR360_NO_PAUSE pause
exit /b 0

:python_fail
echo.
echo [ERROR] The selected Python interpreter stopped working.
goto :fail

:venv_fail
echo.
echo [ERROR] Python could not create a working virtual environment.
echo Repair or reinstall 64-bit Python 3.12-3.14 with venv and Tkinter.
echo Also check that this folder is writable and is not blocked by antivirus.
goto :fail

:dependency_fail
echo.
echo [ERROR] Python is working, but runtime dependency installation failed.
echo Check the package error above, your network connection, and pip access.
goto :fail

:fail
echo.
echo Setup failed. No system Python files were changed.
if not defined VR360_NO_PAUSE pause
exit /b 1
