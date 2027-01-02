@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "LF_PY=%LOCALAPPDATA%\LaneForge\runtime-v1\env\Scripts\python.exe"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
if not exist "game\phase3.py" (
  echo Extract phase4-check.cmd and the readiness folder beside search.cmd.
  popd
  exit /b 1
)
if not exist "%LF_PY%" (
  echo Run search.cmd --status once to prepare the LaneForge Python runtime.
  popd
  exit /b 1
)
"%LF_PY%" -B -u -m readiness.check %*
set "RESULT=%errorlevel%"
popd
exit /b %RESULT%
