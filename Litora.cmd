@echo off
if exist "%LOCALAPPDATA%\Programs\Litora\Litora.exe" (
  start "" "%LOCALAPPDATA%\Programs\Litora\Litora.exe"
) else (
  cd /d "%~dp0"
  ".venv\Scripts\python.exe" -m litora.server
)
