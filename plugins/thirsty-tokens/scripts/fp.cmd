@echo off
rem Launcher for Codex on Windows, where bash may be missing. Same job as scripts/fp.
setlocal
rem Never start a py.exe that happens to lie in the project folder.
set NoDefaultCurrentDirectoryInExePath=1
for %%P in (py python python3) do (
  %%P -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>nul && (
    %%P "%~dp0.." %*
    exit /b
  )
)
if "%~1"=="hook" exit /b 0
if "%~1"=="prompt" exit /b 0
echo thirsty-tokens: Python 3.8+ not found>&2
exit /b 1
