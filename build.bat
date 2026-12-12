@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || exit /b 1
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip install -r requirements.txt || exit /b 1
call npm ci --ignore-scripts --include=optional || exit /b 1
"%PY%" -m unittest discover -s tests -v || exit /b 1
set "QT_OPENGL=software"
set "QT_QUICK_BACKEND=software"
set "QTWEBENGINE_CHROMIUM_FLAGS=--single-process --disable-gpu --disable-gpu-compositing"
"%PY%" -m scripts.qt_flow || exit /b 1
"%PY%" -m PyInstaller --clean --noconfirm GeoStampStudio.spec || exit /b 1
start "" /wait "dist\GeoStampStudio\GeoStampStudio.exe" --smoke
if errorlevel 1 exit /b 1
copy /Y scripts\Start-Compatible.cmd dist\GeoStampStudio\ >nul || exit /b 1
"%PY%" -c "import shutil; shutil.make_archive('dist/GeoStampStudio-Windows-x64','zip','dist','GeoStampStudio')" || exit /b 1
echo Build complete.
