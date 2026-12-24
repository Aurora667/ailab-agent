@echo off
setlocal
set "LAUNCHER=%~dp0scripts\service_manager.py"
if defined AILAB_PYTHONW if exist "%AILAB_PYTHONW%" goto run
if exist "D:\Anaconda3\envs\langchain_ptc\pythonw.exe" (
    set "AILAB_PYTHONW=D:\Anaconda3\envs\langchain_ptc\pythonw.exe"
    goto run
)
if defined CONDA_PREFIX if /i "%CONDA_DEFAULT_ENV%"=="langchain_ptc" if exist "%CONDA_PREFIX%\pythonw.exe" (
    set "AILAB_PYTHONW=%CONDA_PREFIX%\pythonw.exe"
    goto run
)
where conda >nul 2>&1
if errorlevel 1 (
    echo Cannot find the langchain_ptc Conda environment.
    echo Set AILAB_PYTHONW to the environment's pythonw.exe and retry.
    pause
    exit /b 1
)
call conda run --no-capture-output -n langchain_ptc pythonw "%LAUNCHER%" %*
exit /b %errorlevel%
:run
start "AILab" "%AILAB_PYTHONW%" "%LAUNCHER%" %*
