@echo off
rem ---------------------------------------------------------------------------
rem  Jednorazova priprava flashky (spoustite na PC s internetem).
rem  Stahne knihovny do slozky lib\ NA FLASHCE. Na PC se nic neinstaluje,
rem  pip pouziva jen docasnou slozku na flashce a nema zadnou cache.
rem ---------------------------------------------------------------------------
setlocal EnableExtensions
set "APPDIR=%~dp0.."
for %%A in ("%APPDIR%") do set "APPDIR=%%~fA"
cd /d "%APPDIR%"

call "%APPDIR%\nastroje\prostredi.bat"
if errorlevel 1 goto :neni_python

echo Python: %PY%
echo Knihovny se ulozi do: %APPDIR%\lib
echo.
"%PY%" -m pip install --no-cache-dir --disable-pip-version-check --upgrade --target "%APPDIR%\lib" -r "%APPDIR%\requirements.txt"
if errorlevel 1 goto :selhalo
echo.
echo Lokalni AI: stahuji llama-server a model do slozek ai a model na flashce...
echo Vychozi: model 7B (presny) a 3B (rychly), celkem asi 7 GB. Jen 3B: parametr --rychly
"%PY%" "%APPDIR%\nastroje\priprav_ai.py" %*
if errorlevel 1 goto :selhalo
echo.
echo Hotovo. Aplikaci spustte souborem start.bat.
pause
exit /b 0

:selhalo
echo.
echo Priprava selhala - viz vypis vyse.
pause
exit /b 1

:neni_python
echo Python nebyl nalezen.
echo Stahnete WinPython - verze "dot" staci - z https://winpython.github.io
echo a rozbalte ho do slozky %APPDIR%\python
pause
exit /b 1
