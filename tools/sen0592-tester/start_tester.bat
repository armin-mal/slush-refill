@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Erstelle virtuelle Python-Umgebung...
    python -m venv .venv
    if errorlevel 1 (
        echo Fehler beim Erstellen der virtuellen Python-Umgebung!
        pause
        exit /b 1
    )
)

.venv\Scripts\python.exe -c "import serial; import minimalmodbus; import matplotlib" >nul 2>&1
if errorlevel 1 (
    echo Installiere benoetigte Pakete: pyserial, minimalmodbus, matplotlib...
    .venv\Scripts\python.exe -m pip install --upgrade pip
    if errorlevel 1 exit /b 1
    .venv\Scripts\python.exe -m pip install pyserial minimalmodbus matplotlib
    if errorlevel 1 exit /b 1
)

echo Starte SEN0592 Live-GUI...
.venv\Scripts\python.exe gui.py
pause
