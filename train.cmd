@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if "%LF_SEARCH%"=="1" (
  title LaneForge - Phase 3
  echo LaneForge - Origins information-set search
  goto runtime
)
title LaneForge - Phase 2
echo LaneForge - Origins BO3
if "%~1"=="" echo Training runs until stopped. Press Ctrl+C once to save at the end of a round.
echo.
:runtime
set "LF_RUNTIME=%LOCALAPPDATA%\LaneForge\runtime-v1"
set "LF_UV=%LF_RUNTIME%\uv.exe"
set "LF_PY=%LF_RUNTIME%\env\Scripts\python.exe"
set "UV_CACHE_DIR=%LF_RUNTIME%\cache"
set "UV_PYTHON_INSTALL_DIR=%LF_RUNTIME%\python"
set "UV_NATIVE_TLS=true"
set "UV_HTTP_TIMEOUT=120"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
if not exist "%LF_RUNTIME%" mkdir "%LF_RUNTIME%"
if not exist "%LF_RUNTIME%" goto failed
if not exist "%LF_UV%" call :get_uv
if not exist "%LF_UV%" goto failed
if exist "%LF_PY%" goto numpy
echo Preparing a private Python 3.12 environment...
"%LF_UV%" venv --no-config --no-project --managed-python --python 3.12 "%LF_RUNTIME%\env"
if errorlevel 1 goto failed
:numpy
"%LF_UV%" pip install --no-config --python "%LF_PY%" --only-binary :all: -r "%~dp0requirements.txt"
if errorlevel 1 goto failed
if "%LF_SEARCH%"=="1" goto search
"%LF_PY%" -u -m game.phase2 %*
if errorlevel 1 goto failed
goto finish
:search
"%LF_PY%" -u -m game.phase3 %*
if errorlevel 1 goto failed
:finish
popd
exit /b 0

:get_uv
echo Downloading the verified Windows package manager from PyPI...
powershell.exe -NoLogo -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue';" ^
  "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;" ^
  "$zip=Join-Path $env:LF_RUNTIME ('uv-'+[guid]::NewGuid()+'.zip');" ^
  "$url='https://files.pythonhosted.org/packages/38/82/94f08992eeb193dc3d5baac437d1867cd37f040f34c7b1a4b1bde2bc4b4b/uv-0.8.22-py3-none-win_amd64.whl';" ^
  "try { Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip;" ^
  "if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne 'cda349c9ea53644d8d9ceae30db71616b733eb5330375ab4259765aef494b74e') {throw 'uv download failed integrity check'};" ^
  "Add-Type -AssemblyName System.IO.Compression.FileSystem; $z=[IO.Compression.ZipFile]::OpenRead($zip);" ^
  "try { [IO.Compression.ZipFileExtensions]::ExtractToFile($z.GetEntry('uv-0.8.22.data/scripts/uv.exe'),$zip+'.exe'); [IO.File]::Move($zip+'.exe',$env:LF_UV) } finally { $z.Dispose() }" ^
  "} finally { [IO.File]::Delete($zip); [IO.File]::Delete($zip+'.exe') }"
exit /b %errorlevel%

:failed
echo.
if "%LF_SEARCH%"=="1" goto searchfailed
echo LaneForge stopped. Check the message above. You can run train.cmd again to resume.
echo For a GPU diagnostic use train.cmd --check-gpu. To train on CPU use train.cmd --device cpu.
popd
if "%~1"=="" pause
exit /b 1

:searchfailed
echo Search stopped. Check the message above. Phase 2 training files are unchanged.
popd
if "%~1"=="" pause
exit /b 1
