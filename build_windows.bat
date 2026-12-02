@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1

if not exist "tools\ffmpeg\ffmpeg.exe" (
    echo [ERROR] FFmpeg binaries are required to build the portable release.
    echo See tools\ffmpeg\README.md for download and placement instructions.
    exit /b 1
)
if not exist "tools\ffmpeg\ffprobe.exe" (
    echo [ERROR] FFprobe is missing. See tools\ffmpeg\README.md.
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating the dedicated Python environment...
    call install_windows.bat --no-pause
    if errorlevel 1 exit /b 1
)

echo Installing application and build dependencies...
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
if errorlevel 1 exit /b 1

echo Running tests...
.venv\Scripts\python.exe -m unittest discover -s tests -v
if errorlevel 1 exit /b 1

echo Building the Windows onedir application...
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean VR360Studio.spec
if errorlevel 1 exit /b 1

echo Creating the ZIP release and SHA-256 checksum...
.venv\Scripts\python.exe package_release.py
if errorlevel 1 exit /b 1

echo.
echo Build complete: dist\VR360Studio\VR360Studio.exe
echo Release archives and checksums are in the release folder.
echo Keep the entire VR360Studio folder together when distributing it.
endlocal
