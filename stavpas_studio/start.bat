@echo off
rem Stavpas Studio - spusteni z flashky bez instalace.
setlocal EnableExtensions
set "APPDIR=%~dp0"
if "%APPDIR:~-1%"=="\" set "APPDIR=%APPDIR:~0,-1%"
cd /d "%APPDIR%"

call "%APPDIR%\nastroje\prostredi.bat"
if errorlevel 1 goto :chyba

start "" "%PYW%" "%APPDIR%\stavpas_studio.py" %*
exit /b 0

:chyba
echo.
echo  Python nebyl nalezen.
echo.
echo  Na flashce chybi prenosny Python a na tomto PC neni Python nainstalovany.
echo  Rozbalte WinPython do slozky:  %APPDIR%\python
echo  a jednou spustte nastroje\priprav_flashku.bat  (podrobnosti v README.md).
echo.
pause
exit /b 1
