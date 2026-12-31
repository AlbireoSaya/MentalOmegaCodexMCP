@echo off
setlocal
chcp 65001 >nul
"%~dp0Dev\Python\Scripts\python.exe" -X utf8 "%~dp0工具\mo_agent.py" %*
exit /b %errorlevel%
