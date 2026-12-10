@echo off
rem ---------------------------------------------------------------------------
rem  Spolecne nastaveni prostredi pro start.bat, start_ladeni.bat a priprav_flashku.bat
rem  - presmeruje TEMP, profil uzivatele a cache knihoven na flashku
rem  - najde Python: nejdriv prenosny (WinPython) na flashce, pak Python na PC
rem  Vstup:  APPDIR = slozka aplikace (bez koncoveho lomitka)
rem  Vystup: PY = python.exe, PYW = pythonw.exe (bez konzoloveho okna)
rem ---------------------------------------------------------------------------

set "DATA=%APPDIR%\data"
for %%D in ("%DATA%" "%DATA%\tmp" "%DATA%\home" "%DATA%\home\AppData\Roaming" "%DATA%\home\AppData\Local" "%DATA%\cache" "%DATA%\config" "%DATA%\logs" "%DATA%\projekty" "%DATA%\rozpracovane") do (
    if not exist "%%~D" mkdir "%%~D" >nul 2>&1
)

rem --- docasne soubory a profil -> flashka ---
set "TEMP=%DATA%\tmp"
set "TMP=%DATA%\tmp"
set "HOME=%DATA%\home"
set "USERPROFILE=%DATA%\home"
set "APPDATA=%DATA%\home\AppData\Roaming"
set "LOCALAPPDATA=%DATA%\home\AppData\Local"
set "MPLCONFIGDIR=%DATA%\cache\matplotlib"
set "MPLBACKEND=Agg"
set "IPYTHONDIR=%DATA%\home\.ipython"
set "JUPYTER_CONFIG_DIR=%DATA%\home\.jupyter"
set "LLAMA_CACHE=%DATA%\cache\llama"
set "PIP_NO_CACHE_DIR=1"
set "PIP_CACHE_DIR=%DATA%\cache\pip"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONPATH=%APPDIR%\lib"

rem --- 1) prenosny Python na flashce ---
set "PY="
if exist "%APPDIR%\python\python.exe" set "PY=%APPDIR%\python\python.exe"
if defined PY goto :mame_python
for /d %%W in ("%APPDIR%\python\WPy*" "%APPDIR%\WPy*") do (
    for /d %%P in ("%%~W\python*") do (
        if exist "%%~P\python.exe" set "PY=%%~P\python.exe"
    )
)
if defined PY goto :mame_python

rem --- 2) Python nainstalovany na PC (jen se cte, nic se do nej neinstaluje) ---
for %%X in (python.exe) do set "PY=%%~$PATH:X"
if not defined PY goto :neni_python
rem Odkaz na Microsoft Store (WindowsApps) neni skutecny Python.
echo "%PY%" | find /i "\WindowsApps\" >nul && set "PY="
if not defined PY goto :neni_python
"%PY%" -c "import sys" >nul 2>&1 || set "PY="
if not defined PY goto :neni_python

:mame_python
for %%F in ("%PY%") do set "PYDIR=%%~dpF"
set "PYW=%PYDIR%pythonw.exe"
if not exist "%PYW%" set "PYW=%PY%"
exit /b 0

:neni_python
set "PY="
set "PYW="
exit /b 1
