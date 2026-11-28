@echo off
setlocal
echo [1/3] Installing Python dependencies...
pip install -r requirements.txt

echo.
echo [2/3] Building standalone PC Drop.exe...
pyinstaller --clean --noconfirm --onefile --windowed --icon=icon.ico --add-data "icon.ico;." --collect-all customtkinter --hidden-import PIL._tkinter_finder --name "PC Drop" PC_Drop.pyw
if errorlevel 1 (
    echo PyInstaller build failed.
    pause
    exit /b 1
)

echo.
echo [3/3] Compiling Windows Installer with Inno Setup...
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"

if "%ISCC%"=="" (
    echo Inno Setup 6 not found. Install via: winget install -e --id JRSoftware.InnoSetup
    echo Portable EXE ready at: dist\PC Drop.exe
    pause
    exit /b 0
)

"%ISCC%" installer.iss
if errorlevel 1 (
    echo Inno Setup compilation failed.
    pause
    exit /b 1
)

echo.
echo Build complete!
echo Portable EXE:   dist\PC Drop.exe
echo Windows Setup:  Output\PC_Drop_Setup.exe
pause