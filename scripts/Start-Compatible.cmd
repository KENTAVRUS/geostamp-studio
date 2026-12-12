@echo off
setlocal
cd /d "%~dp0"
set "QT_OPENGL=software"
set "QT_QUICK_BACKEND=software"
set "QTWEBENGINE_CHROMIUM_FLAGS=--single-process --disable-gpu --disable-gpu-compositing"
start "" "GeoStampStudio.exe"
