@echo off
rem ------------------------------------------------------------------
rem  Baut PoolCheck.exe mit Nuitka und daraus das Setup mit Inno Setup.
rem  Ergebnis: dist\PoolCheck_Setup_<Version>.exe
rem  Voraussetzungen: Python 3.12 (von python.org), Inno Setup 6
rem ------------------------------------------------------------------
setlocal
cd /d "%~dp0"

for /f "usebackq delims=" %%v in (`python -c "import poolcheck; print(poolcheck.__version__)"`) do set "VERSION=%%v"
if not defined VERSION (
    echo FEHLER: Python nicht gefunden oder Version nicht lesbar.
    exit /b 1
)
echo === PoolCheck %VERSION% wird gebaut ===

echo.
echo [1/4] Werkzeuge installieren ...
python -m pip install --upgrade -r requirements-dev.txt || exit /b 1

echo.
echo [2/4] Tests ...
python -m pytest -q || exit /b 1

echo.
echo [3/4] Kompilieren mit Nuitka (dauert beim ersten Mal einige Minuten) ...
python -m nuitka ^
    --standalone ^
    --assume-yes-for-downloads ^
    --enable-plugin=tk-inter ^
    --nofollow-import-to=numpy --nofollow-import-to=pandas ^
    --nofollow-import-to=PIL --nofollow-import-to=lxml ^
    --windows-console-mode=disable ^
    --windows-icon-from-ico=assets\icon.ico ^
    --include-data-files=assets\icon.ico=assets\icon.ico ^
    --company-name="plange-dev" ^
    --product-name="PoolCheck" ^
    --file-description="PoolCheck fuer Interleaf/QuickSilver-Dateien" ^
    --file-version=%VERSION% ^
    --product-version=%VERSION% ^
    --output-dir=build ^
    PoolCheck.py || exit /b 1

echo.
echo [4/4] Setup erstellen mit Inno Setup ...
set "ISCC="
where iscc >nul 2>nul && set "ISCC=iscc"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo FEHLER: Inno Setup 6 nicht gefunden. Download: https://jrsoftware.org/isdl.php
    exit /b 1
)
"%ISCC%" /Qp /DMyAppVersion=%VERSION% installer\PoolCheck.iss || exit /b 1

echo.
echo === Fertig: dist\PoolCheck_Setup_%VERSION%.exe ===
endlocal
