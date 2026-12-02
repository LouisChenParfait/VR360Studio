@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
set "VR360_ROOT=%~dp0"
set "VR360_PYTHON=%VR360_ROOT%.venv\Scripts\python.exe"

if not exist "%VR360_PYTHON%" goto :install
"%VR360_PYTHON%" -c "import sys" >nul 2>&1
if errorlevel 1 goto :install
goto :check_dependencies

:install
echo The dedicated environment is missing or damaged. Running setup...
call "%VR360_ROOT%install_windows.bat" --no-pause
if errorlevel 1 goto :environment_fail
if not exist "%VR360_PYTHON%" goto :environment_fail
"%VR360_PYTHON%" -c "import sys" >nul 2>&1
if errorlevel 1 goto :environment_fail

:check_dependencies
"%VR360_PYTHON%" -c "import numpy, scipy, PIL, cv2" >nul 2>&1
if not errorlevel 1 goto :launch
echo Installing missing runtime dependencies...
"%VR360_PYTHON%" -m pip install --disable-pip-version-check -r "%VR360_ROOT%requirements.txt"
if errorlevel 1 goto :dependency_fail

:launch
if "%~1"=="" (
    "%VR360_PYTHON%" "%VR360_ROOT%VR360Studio.py" --gui
) else (
    "%VR360_PYTHON%" "%VR360_ROOT%VR360Studio.py" %*
)
set "VR360_EXIT=%ERRORLEVEL%"
if not "%VR360_EXIT%"=="0" (
    echo.
    echo VR360 Studio exited with code %VR360_EXIT%.
    if /i not "%VR360_NO_PAUSE%"=="1" pause
)
exit /b %VR360_EXIT%

:environment_fail
echo.
echo [ERROR] The dedicated Python environment could not be created.
echo Review the setup error above. Repair Python if its executable is missing.
goto :fail

:dependency_fail
echo.
echo [ERROR] Runtime dependencies could not be installed.
echo Review the package error above and check your network and pip access.

:fail
if /i not "%VR360_NO_PAUSE%"=="1" pause
exit /b 1
