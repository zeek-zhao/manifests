@echo off
REM ============================================
REM manifest 聚合完整性测试 TC1-TC6（在 WSL 内执行）
REM 前置：先运行 run_pipeline.bat 或 bash create_mirror.sh
REM 结果明细见 output\test_report.txt
REM ============================================
setlocal
for /f "usebackq delims=" %%i in (`wsl -e wslpath -a "%~dp0."`) do set "WDIR=%%i"
echo 工作目录: %WDIR%
wsl -e bash -c "cd '%WDIR%' && python3 verify_manifest.py"
set RC=%errorlevel%
echo.
if "%RC%"=="0" (echo ===== ALL TESTS PASSED =====) else (echo ===== TESTS FAILED exit %RC% =====)
endlocal & exit /b %RC%