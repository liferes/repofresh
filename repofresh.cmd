@echo off
setlocal EnableExtensions
title repofresh

set "SCRIPT=%~dp0repofresh.py"
if not exist "%SCRIPT%" (
    echo.
    echo   repofresh.py is missing next to this launcher.
    echo.
    pause
    exit /b 1
)

rem ---------------------------------------------------------------- find python
set "PY="
set "PY_ARGS="

where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
    if not errorlevel 1 (
        set "PY=py"
        set "PY_ARGS=-3"
        goto run
    )
)

for /f "delims=" %%P in ('where python 2^>nul') do (
    echo %%P | find /i "WindowsApps" >nul
    if errorlevel 1 if not defined PY set "PY=%%P"
)
if defined PY (
    "%PY%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
    if errorlevel 1 set "PY="
)
if defined PY goto run

for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if exist "%%D\python.exe" set "PY=%%D\python.exe"
)
if defined PY (
    "%PY%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
    if errorlevel 1 set "PY="
)
if defined PY goto run

rem ---------------------------------------------------------------- bootstrap
echo.
echo   repofresh
echo.
echo   checking python ......... not found
echo.
echo   repofresh needs python 3.9 or newer to run. nothing else.
echo   it installs for this user only, from python.org.
echo.
set "ANSWER="
set /p "ANSWER=  install python 3.12.10?  [Y/n] "
if /i "%ANSWER%"=="n" goto no_python
if /i "%ANSWER%"=="no" goto no_python

set "VERSION=3.12.10"
set "INSTALLER=%TEMP%\repofresh-python-%VERSION%.exe"
set "URL=https://www.python.org/ftp/python/%VERSION%/python-%VERSION%-amd64.exe"

echo.
echo   download python %VERSION%  (25.7 MB)
curl.exe --fail --silent --show-error --location --output "%INSTALLER%" "%URL%"
if errorlevel 1 goto download_failed

for %%A in ("%INSTALLER%") do set "SIZE=%%~zA"
if not defined SIZE goto download_failed
if %SIZE% LSS 10000000 goto download_failed

echo   install  python %VERSION%
"%INSTALLER%" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_launcher=0 SimpleInstall=1
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" goto installed
if "%RC%"=="3010" goto installed
goto install_failed

:installed
del "%INSTALLER%" >nul 2>nul

set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "PY=%%D\python.exe"
    )
)
if not exist "%PY%" goto install_failed

"%PY%" --version > "%TEMP%\repofresh-pyver.txt" 2>&1
set "PYVER="
set /p "PYVER="<"%TEMP%\repofresh-pyver.txt"
del "%TEMP%\repofresh-pyver.txt" >nul 2>nul
echo   verify   %PYVER%  ok
echo.
echo   running repofresh
echo.

:run
if defined PY_ARGS (
    %PY% %PY_ARGS% "%SCRIPT%" %*
) else (
    "%PY%" "%SCRIPT%" %*
)
exit /b %errorlevel%

:no_python
echo.
echo   python is required. install it from:
echo     https://www.python.org/downloads/
echo.
exit /b 1

:download_failed
echo   failed: could not download python
echo   check your internet, or install it from:
echo     https://www.python.org/downloads/
echo.
exit /b 1

:install_failed
echo   failed: the python installer did not finish
echo   install it by hand from:
echo     https://www.python.org/downloads/
echo.
exit /b 1
