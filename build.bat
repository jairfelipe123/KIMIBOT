@echo off
setlocal EnableDelayedExpansion

:: ============================================================================
:: build.bat — Kimibot v2.0.0 build script
:: Produces a standalone Windows x64 exe via PyInstaller.
::
:: Usage:  build.bat
:: Output: dist\Kimibot.exe
:: ============================================================================

echo.
echo  ================================================
echo   KIMIBOT Build Script — v2.0.0
echo  ================================================
echo.

:: --------------------------------------------------------------------------
:: Step 1 — Activate virtual environment if one exists
:: --------------------------------------------------------------------------
if exist "venv\Scripts\activate.bat" (
    echo [1/4] Activating virtual environment...
    call venv\Scripts\activate.bat
    if !ERRORLEVEL! NEQ 0 (
        echo [ERROR] Failed to activate venv. Check venv integrity.
        goto :fail
    )
    echo       venv activated.
) else (
    echo [1/4] No venv found — using system Python.
    echo       Tip: create one with:  python -m venv venv
)
echo.

:: --------------------------------------------------------------------------
:: Step 2 — Verify Python is available
:: --------------------------------------------------------------------------
python --version >nul 2>&1
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Python not found in PATH. Install Python 3.9+ and retry.
    goto :fail
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do set PYVER=%%v
echo        Using: %PYVER%
echo.

:: --------------------------------------------------------------------------
:: Step 3 — Install / refresh dependencies
:: --------------------------------------------------------------------------
echo [2/4] Installing dependencies from requirements.txt...
pip install -r requirements.txt --quiet --upgrade
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] pip install failed. Check requirements.txt and network access.
    goto :fail
)
echo       Dependencies OK.
echo.

:: --------------------------------------------------------------------------
:: Step 4 — Verify PyInstaller is available after install
:: --------------------------------------------------------------------------
python -m PyInstaller --version >nul 2>&1
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] PyInstaller not found after install. Check requirements.txt.
    goto :fail
)

:: --------------------------------------------------------------------------
:: Step 5 — Clean any previous build artefacts and run PyInstaller
:: --------------------------------------------------------------------------
echo [3/4] Running PyInstaller...
echo.

:: --clean        wipes the PyInstaller cache and temp folder before building
:: --noconfirm    overwrites dist\ without prompting
python -m PyInstaller --clean --noconfirm Kimibot.spec
if !ERRORLEVEL! NEQ 0 (
    echo.
    echo [ERROR] PyInstaller failed. Review the output above for details.
    goto :fail
)

:: --------------------------------------------------------------------------
:: Step 6 — Confirm output exists and report its path + size
:: --------------------------------------------------------------------------
echo.
echo [4/4] Verifying output...

set EXE_PATH=%~dp0dist\Kimibot.exe

if not exist "!EXE_PATH!" (
    echo [ERROR] Expected output not found: !EXE_PATH!
    goto :fail
)

:: Get file size in bytes using wmic
for /f "tokens=*" %%s in ('wmic datafile where "name='!EXE_PATH:\=\\!'" get FileSize /value 2^>nul ^| find "FileSize"') do (
    for /f "tokens=2 delims==" %%b in ("%%s") do set EXE_BYTES=%%b
)

:: Convert bytes to MB for readability (integer division)
if defined EXE_BYTES (
    set /a EXE_MB=!EXE_BYTES! / 1048576
    set SIZE_STR=!EXE_MB! MB
) else (
    set SIZE_STR=unknown size
)

echo.
echo  ================================================
echo   BUILD SUCCEEDED
echo  ================================================
echo.
echo   Output : !EXE_PATH!
echo   Size   : !SIZE_STR!
echo.
echo   The exe is self-contained. No Python required
echo   on the target machine. Run as Administrator.
echo.
echo Build complete: dist/Kimibot.exe
goto :end

:fail
echo.
echo  ================================================
echo   BUILD FAILED
echo  ================================================
echo.
echo   Check the errors above, fix them, and retry.
echo.
exit /b 1

:end
endlocal
exit /b 0
