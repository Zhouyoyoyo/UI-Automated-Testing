@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
pushd "%~dp0" || exit /b 2
if not "%~1"=="" if /i not "%~1"=="offline" (
    echo Usage: run_demo.cmd [offline]
    goto :error
)

if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto :error
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys; sys.exit(sys.version_info < (3,11))"
if errorlevel 1 (
    echo Please install Python 3.11 or newer and use it for .venv.
    goto :error
)
"%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :error

set "BROWSER=chromium"
for %%D in ("%ProgramFiles(x86)%" "%ProgramFiles%" "%LocalAppData%") do (
    if exist "%%~D\Microsoft\Edge\Application\msedge.exe" set "BROWSER=msedge"
)
if "%BROWSER%"=="chromium" (
    "%PY%" -m playwright install chromium
    if errorlevel 1 goto :error
)

if /i "%~1"=="offline" (
    "%PY%" -m pytest --browser "%BROWSER%" -q
) else (
    "%PY%" -m pytest --live --browser "%BROWSER%" --headed --slowmo 350 -q
)
set "RESULT=%ERRORLEVEL%"
if %RESULT% LEQ 1 if exist "reports\index.html" start "" "%CD%\reports\index.html"
if %RESULT% GTR 1 pause
popd
exit /b %RESULT%

:error
echo Could not prepare the demo. Check the messages above.
pause
popd
exit /b 2
