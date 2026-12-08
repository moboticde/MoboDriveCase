@echo off
setlocal EnableExtensions EnableDelayedExpansion
title EOL – Install third-party prerequisites (interactive except .NET)
rem keep window open on errors
set "LOG=%TEMP%\eol_prereqs_install.log"

rem ===== Elevate to Administrator =====
net session >nul 2>&1
if errorlevel 1 (
  echo Requesting Administrator privileges...
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "Start-Process -FilePath 'cmd.exe' -ArgumentList '/c','""%~f0""' -Verb RunAs -WorkingDirectory '%cd%'"
  exit /b
)

rem ===== Paths (relative to this .bat) =====
set "BASE=%~dp0"
set "DOTNET=%BASE%portable_python\drivers\.NET\dotnet-sdk-9.0.306-win-x64.exe"
set "ICHAUS_GUI=%BASE%portable_python\drivers\IC-Haus\MHM_1SO_gui_D11rte\setup.exe"
set "ICHAUS_MB5U=%BASE%portable_python\drivers\IC-Haus\MB5U Driver-6.3.0_libusb1.0.21.exe"
set "PCAN=%BASE%portable_python\drivers\PCAN\PeakOemDrv.exe"

(
  echo ===============================================================
  echo [%DATE% %TIME%] Start - %USERNAME%
  echo Script=%~f0
  echo Base=%BASE%
  echo DOTNET=%DOTNET%
  echo ICHAUS_GUI=%ICHAUS_GUI%
  echo ICHAUS_MB5U=%ICHAUS_MB5U%
  echo PCAN=%PCAN%
  echo ===============================================================
) > "%LOG%"

echo.
echo [STEP] .NET 9 SDK (interactive)
call :RunInteractive "%DOTNET%" ".NET SDK" || goto :Fatal

echo.
echo [STEP] IC-Haus GUI / Tool (interactive)
call :RunInteractive "%ICHAUS_GUI%" "IC-Haus GUI" || goto :Fatal

echo.
echo [STEP] IC-Haus MB5U driver (interactive)
call :RunInteractive "%ICHAUS_MB5U%" "IC-Haus MB5U driver" || goto :Fatal

echo.
echo [STEP] PCAN driver (interactive)
call :RunInteractive "%PCAN%" "PCAN driver" || goto :Fatal


echo.
echo [OK] All prerequisites processed.
echo Log: %LOG%
if exist "%LOG%" start "" notepad "%LOG%"
pause
endlocal & exit /b 0

rem ---------- FUNCTIONS -------------------------------------------------

:RunInteractive
set "SETUP=%~1"
set "LABEL=%~2"
if not exist "%SETUP%" (
  echo [SKIP] %LABEL% not found: %SETUP%
  >> "%LOG%" echo [SKIP] %LABEL% not found: %SETUP%
  exit /b 0
)
echo [INFO] Launching %LABEL% (no command-line switches)...
>> "%LOG%" echo [RUN ] %LABEL%: "%SETUP%"
start "" /wait "%SETUP%"
set "RC=%errorlevel%"
>> "%LOG%" echo [RC  ] %LABEL% => %RC%
if "%RC%"=="0"    exit /b 0
if "%RC%"=="3010" exit /b 0
if "%RC%"=="1641" exit /b 0
if "%RC%"=="1638" exit /b 0
exit /b %RC%

:Fatal
echo.
echo [HALT] An error occurred. See log: %LOG%
if exist "%LOG%" start "" notepad "%LOG%"
pause
endlocal & exit /b 1
