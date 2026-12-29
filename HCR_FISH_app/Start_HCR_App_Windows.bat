@echo off
setlocal
title HCR FISH app
rem Starts the HCR FISH app. On a new computer it first installs Python and the libraries,
rem for this user only, in one folder: %LOCALAPPDATA%\HCR_FISH_app_env
cd /d "%~dp0" 2>nul || pushd "%~dp0"

rem A conda environment called "fish" (used while writing the app) is used only if it has all the libraries.
set "PY=%USERPROFILE%\miniforge3\envs\fish\python.exe"
if not exist "%PY%" goto own_env
"%PY%" -c "import numpy, scipy, skimage, pandas, matplotlib, PIL, tornado, nd2, dask, tifffile, imagecodecs, openpyxl" >nul 2>nul
if not errorlevel 1 goto run

:own_env
set "ENVDIR=%LOCALAPPDATA%\HCR_FISH_app_env"
set "PY=%ENVDIR%\venv\Scripts\python.exe"
rem installed.txt is a copy of the library list. It is written only after a successful setup.
if not exist "%PY%" goto setup
fc /b requirements.txt "%ENVDIR%\installed.txt" >nul 2>nul
if not errorlevel 1 goto run

:setup
echo.
echo   First start on this computer: installing Python and the libraries.
echo   This needs the internet and can take several minutes. Please keep this window open.
echo.
if not exist "%ENVDIR%" mkdir "%ENVDIR%"
if exist "%ENVDIR%\installed.txt" del "%ENVDIR%\installed.txt"
set "UV=%ENVDIR%\uv.exe"
set "UV_PYTHON_INSTALL_DIR=%ENVDIR%\python"
set "UV_CACHE_DIR=%ENVDIR%\cache"
set "UV_PYTHON_PREFERENCE=only-managed"
if exist "%UV%" goto have_uv
echo   Step 1 of 3: downloading the installer (uv, from github.com/astral-sh)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; $z=Join-Path $env:ENVDIR 'uv.zip'; Invoke-WebRequest -UseBasicParsing 'https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip' -OutFile $z; Expand-Archive $z $env:ENVDIR -Force; Remove-Item $z"
if not exist "%UV%" goto failed
:have_uv
echo   Step 2 of 3: installing Python
"%UV%" venv --clear --no-project --python 3.12 "%ENVDIR%\venv"
if errorlevel 1 goto failed
echo   Step 3 of 3: installing the libraries
"%UV%" pip install --python "%PY%" -r requirements.txt
if errorlevel 1 goto failed
"%PY%" -c "import numpy, scipy, skimage, pandas, matplotlib, PIL, tornado, nd2, dask, tifffile, imagecodecs, openpyxl"
if errorlevel 1 goto failed
copy /y requirements.txt "%ENVDIR%\installed.txt" >nul
if exist "%ENVDIR%\cache" rmdir /s /q "%ENVDIR%\cache"
echo.
echo   Setup is finished. Next time the app starts right away.

:run
"%PY%" server.py %*
if not errorlevel 1 goto end
echo.
echo   The app stopped because of a problem. See "If something goes wrong" in README.md in the app folder.
goto end

:failed
echo.
echo   The setup did not finish. Check your internet connection and double-click this file again.
echo   If it keeps failing, the computer may block downloads. Ask your IT support, and show them the text above.

:end
pause
