@echo off
setlocal
chcp 65001 >nul 2>nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONDONTWRITEBYTECODE=1"
cd /d "%~dp0" || goto :failed
title CPC1 - Ton kho va Han su dung
echo.
echo  ============================================
echo   CPC1 - Canh bao Han dung Thuoc
echo  ============================================
echo.

rem Su dung moi truong Python rieng cua du an.
set "VENV_PY=%CD%\.venv\Scripts\python.exe"
if exist "%VENV_PY%" goto :install

rem Tim Python da cai (bao gom Python Install Manager tren Windows 11).
set "BASE_PY="
set "PY_ARGS="
for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-*") do (
    if not defined BASE_PY if exist "%%~fD\python.exe" call :candidate "%%~fD\python.exe"
)
if defined BASE_PY goto :create

where py >nul 2>&1
if not errorlevel 1 (
    py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "BASE_PY=py"
        set "PY_ARGS=-3"
        goto :create
    )
)
where python >nul 2>&1
if not errorlevel 1 call :candidate "python"
if defined BASE_PY goto :create
echo [LOI] Khong tim thay Python 3.10 tro len. Hay cai Python roi chay lai.
goto :failed

:candidate
"%~1" -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if not errorlevel 1 set "BASE_PY=%~1"
exit /b 0

:create
echo [1/3] Tao moi truong .venv...
"%BASE_PY%" %PY_ARGS% -m venv "%CD%\.venv"
if errorlevel 1 goto :failed

:install
if not exist "%VENV_PY%" goto :failed
echo [2/3] Kiem tra va cai thu vien tu requirements.txt...
"%VENV_PY%" -m pip install --disable-pip-version-check -r "%CD%\requirements.txt"
if errorlevel 1 goto :failed
"%VENV_PY%" -m pip check
if errorlevel 1 goto :failed

rem Chi cai dat va kiem tra, khong khoi dong scheduler/NetSuite/email.
if /I "%~1"=="--install-only" (
    echo [OK] Da cai dat va kiem tra day du thu vien.
    exit /b 0
)

echo [3/3] Dang khoi dong server...
echo  Truy cap: http://localhost:8002
echo  Nhan Ctrl+C de dung server
echo.
if /I "%CPC1_DEV_RELOAD%"=="1" (
    "%VENV_PY%" -m uvicorn app:app --host 0.0.0.0 --port 8002 --reload
) else (
    "%VENV_PY%" -m uvicorn app:app --host 0.0.0.0 --port 8002
)
if errorlevel 1 goto :failed
pause
exit /b 0

:failed
echo.
echo [LOI] Chua the cai dat hoac khoi dong CPC1. Xem thong bao loi phia tren.
if /I not "%~1"=="--install-only" pause
exit /b 1
