@echo off
setlocal
set "LF_SEARCH=1"
call "%~dp0train.cmd" %*
exit /b %errorlevel%
