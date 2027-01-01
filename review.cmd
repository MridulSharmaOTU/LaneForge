@echo off
call "%~dp0train.cmd" --review-only %*
exit /b %errorlevel%
