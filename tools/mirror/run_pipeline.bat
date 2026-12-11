@echo off
REM ============================================
REM manifest 聚合流水线：扫描 510/525/535 x branches/qct
REM 展开 + 合并（在 WSL 内执行，需要内网 Gerrit 可达）
REM 运行环境要求：WSL 发行版（repo launcher + python3）
REM ============================================
setlocal
for /f "usebackq delims=" %%i in (`wsl -e wslpath -a "%~dp0."`) do set "WDIR=%%i"
echo 工作目录: %WDIR%
wsl -e bash -c "cd '%WDIR%' && bash create_mirror.sh"
set RC=%errorlevel%
echo.
if "%RC%"=="0" (echo ===== PIPELINE DONE =====) else (echo ===== PIPELINE FAILED exit %RC% =====)
endlocal & exit /b %RC%