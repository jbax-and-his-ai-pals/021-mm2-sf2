@echo off
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "REPO_ROOT=%%~fI"
set "ROM_PATH=%SCRIPT_DIR%mm2_sf2.nes"

set "INJECT_ONLY=0"
set "REBUILD_STATES=0"

:parse_args
if "%~1"=="" goto args_done
if /I "%~1"=="--inject-only" set "INJECT_ONLY=1"
if /I "%~1"=="--dry-run" set "INJECT_ONLY=1"
if /I "%~1"=="--rebuild-states" set "REBUILD_STATES=1"
shift
goto parse_args
:args_done

if not exist "%ROM_PATH%" (
    echo ERROR: ROM not found at "%ROM_PATH%"
    exit /b 1
)

rem --- 1. Locate Mesen.exe ---
set "MESEN_BIN="
if defined MESEN_EXE (
    if exist "%MESEN_EXE%" set "MESEN_BIN=%MESEN_EXE%"
)
if not defined MESEN_BIN (
    for /f "delims=" %%P in ('where Mesen.exe 2^>nul') do (
        if not defined MESEN_BIN set "MESEN_BIN=%%P"
    )
)
if not defined MESEN_BIN (
    for %%C in (
        "%LOCALAPPDATA%\Programs\Mesen\Mesen.exe"
        "%LOCALAPPDATA%\Mesen\Mesen.exe"
        "%USERPROFILE%\Documents\Mesen2\Mesen.exe"
        "C:\tools\Mesen\Mesen.exe"
        "C:\tools\Mesen2\Mesen.exe"
        "C:\Program Files\Mesen\Mesen.exe"
        "C:\Program Files\Mesen2\Mesen.exe"
        "C:\Mesen\Mesen.exe"
        "C:\Mesen2\Mesen.exe"
        "%USERPROFILE%\Downloads\Mesen.exe"
        "%USERPROFILE%\Desktop\Mesen.exe"
    ) do (
        if not defined MESEN_BIN (
            if exist %%C set "MESEN_BIN=%%~C"
        )
    )
)

if not defined MESEN_BIN (
    echo ERROR: Mesen.exe not found.
    echo Set MESEN_EXE to your Mesen.exe path or add Mesen.exe to PATH.
    exit /b 1
)

rem --- 2. Compute 12-char SHA-256 prefix of mm2_sf2.nes ---
set "ROM_HASH="
for /f "skip=1 delims=" %%H in ('certutil -hashfile "%ROM_PATH%" SHA256') do (
    if not defined ROM_HASH (
        set "LINE=%%H"
        set "LINE=!LINE: =!"
        set "ROM_HASH=!LINE:~0,12!"
    )
)

if not defined ROM_HASH (
    echo ERROR: Failed to compute SHA-256 of "%ROM_PATH%"
    exit /b 1
)

set "PACK_DIR=%REPO_ROOT%\build\test-pack\%ROM_HASH%"

rem --- 3. Generate F1-F10 save states if missing or requested ---
if "%REBUILD_STATES%"=="1" goto do_build_states
if not exist "%PACK_DIR%\mm2_sf2_1.mss" goto do_build_states
goto states_ready

:do_build_states
echo Generating F1-F10 save states for ROM %ROM_HASH%...
python "%REPO_ROOT%\tools\build_test_states.py" --mesen "%MESEN_BIN%"
if errorlevel 1 (
    echo ERROR: Failed to generate test save states.
    exit /b 1
)

:states_ready

rem --- 4. Determine Mesen SaveStates directory ---
set "SAVE_DIR="
if defined MESEN_SAVESTATES_DIR (
    set "SAVE_DIR=%MESEN_SAVESTATES_DIR%"
) else (
    for %%M in ("%MESEN_BIN%") do set "MESEN_DIR=%%~dpM"
    if exist "!MESEN_DIR!settings.json" (
        set "SAVE_DIR=!MESEN_DIR!SaveStates"
    ) else (
        set "SAVE_DIR=%USERPROFILE%\Documents\Mesen2\SaveStates"
    )
)

if not exist "%SAVE_DIR%" mkdir "%SAVE_DIR%"

rem --- 5. Inject fresh F1-F10 save states ---
echo Injecting F1-F10 save states into "%SAVE_DIR%"...
copy /Y "%PACK_DIR%\mm2_sf2_*.mss" "%SAVE_DIR%\" >nul
if errorlevel 1 (
    echo ERROR: Failed to copy save states from "%PACK_DIR%" to "%SAVE_DIR%".
    exit /b 1
)

if exist "%PACK_DIR%\slots.txt" (
    echo.
    type "%PACK_DIR%\slots.txt"
    echo.
)

if "%INJECT_ONLY%"=="1" (
    echo [Dry-run / inject-only complete]
    exit /b 0
)

echo Launching Mesen...
start "" "%MESEN_BIN%" "%ROM_PATH%"
endlocal
