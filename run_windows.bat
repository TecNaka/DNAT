@echo off
setlocal
pushd "%~dp0" >nul

rem Pengecekan Administrator dilakukan oleh Python (pesan error lebih jelas).
set "PY=python"
where python >nul 2>&1 || set "PY=py -3"

%PY% windivert_redirect.py %*
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo Program berhenti dengan kode %RC%.
    pause
)

popd
exit /b %RC%
