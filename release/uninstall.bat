@echo off
rem UmeFrame uninstaller (Windows). Double-click it: removes UmeFrame from the Frame and asks whether to keep your
rem settings. Same as "install.bat --uninstall" (options: --purge, --target steamos@<frame address>, --yes).
setlocal
"%~dp0bin\uv.exe" run --no-project --python 3.12 --quiet "%~dp0app\fht_install.py" --uninstall %*
set rc=%errorlevel%
if "%~1"=="" (echo. & pause)
exit /b %rc%