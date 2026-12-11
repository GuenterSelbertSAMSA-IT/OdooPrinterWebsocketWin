@echo off
setlocal
cd /d "%~dp0"
title OdooPrinter - Build

echo ============================================================
echo  OdooPrinter.exe bauen
echo ============================================================
echo.

rem --- Python finden --------------------------------------------------------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY (
    echo [FEHLER] Python wurde nicht gefunden. Bitte Python 3.10+ installieren.
    goto :fail
)

rem --- Virtuelle Umgebung ---------------------------------------------------
if not exist ".venv\Scripts\python.exe" (
    echo [1/5] Erstelle virtuelle Umgebung ...
    %PY% -m venv .venv || goto :fail
) else (
    echo [1/5] Virtuelle Umgebung vorhanden.
)
set "VPY=.venv\Scripts\python.exe"

echo [2/5] Installiere Pakete ...
"%VPY%" -m pip install --quiet --upgrade pip || goto :fail
"%VPY%" -m pip install --quiet --upgrade odoo-print-client pywin32 pystray pillow pyinstaller || goto :fail

rem --- SumatraPDF portable herunterladen -----------------------------------
if exist "SumatraPDF.exe" (
    echo [3/5] SumatraPDF.exe vorhanden.
) else (
    echo [3/5] Lade SumatraPDF portable herunter ...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0get_sumatra.ps1"
    if errorlevel 1 (
        echo [FEHLER] SumatraPDF konnte nicht geladen werden.
        echo          Bitte die portable 64-bit Version manuell von
        echo          https://www.sumatrapdfreader.org herunterladen und als
        echo          SumatraPDF.exe in diesen Ordner legen, dann erneut starten.
        goto :fail
    )
)

echo [4/5] Erzeuge Icon ...
"%VPY%" make_icon.py || goto :fail

echo [5/5] Baue OdooPrinter.exe (dauert 1-2 Minuten) ...
"%VPY%" -m PyInstaller --noconfirm --clean --onefile --noconsole ^
    --name OdooPrinter ^
    --icon icon.ico ^
    --add-binary "SumatraPDF.exe;." ^
    --hidden-import win32print ^
    --hidden-import pystray._win32 ^
    --collect-submodules odoo_print_client ^
    odoo_printer_app.py || goto :fail

copy /y "odoo-printer.ini.example" "dist\odoo-printer.ini.example" >nul

echo.
echo ============================================================
echo  Fertig:  %~dp0dist\OdooPrinter.exe
echo ============================================================
echo.
echo Naechster Schritt: odoo-printer.ini neben die exe legen
echo (Vorlage: dist\odoo-printer.ini.example) und OdooPrinter.exe starten.
echo.
pause
exit /b 0

:fail
echo.
echo Build abgebrochen.
pause
exit /b 1
