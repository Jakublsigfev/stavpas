@echo off
rem Stavpas Studio - spusteni s viditelnou konzoli (pro hledani chyb pri startu).
setlocal EnableExtensions
set "APPDIR=%~dp0"
if "%APPDIR:~-1%"=="\" set "APPDIR=%APPDIR:~0,-1%"
cd /d "%APPDIR%"

call "%APPDIR%\nastroje\prostredi.bat"
if errorlevel 1 goto :chyba
echo Python: %PY%
echo Data:   %DATA%
echo.
"%PY%" "%APPDIR%\stavpas_studio.py" %*
echo.
echo Aplikace skoncila s kodem %errorlevel%.
pause
exit /b 0

:chyba
echo Python nebyl nalezen. Viz README.md.
pause
exit /b 1
