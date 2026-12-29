@echo off
chcp 65001 >nul 2>nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
title CPC1 - Ton kho va Han su dung
echo.
echo  ============================================
echo   CPC1 - Canh bao Han dung Thuoc
echo  ============================================
echo.
echo  Dang khoi dong server...
echo  Truy cap: http://localhost:8002
echo  Nhan Ctrl+C de dung server
echo.
uvicorn app:app --host 0.0.0.0 --port 8002 --reload
pause
