@echo off
if not exist "%~dp0build\rust\release\t27-transfer.exe" (
  echo Start the OS once with do.py boot --screen to build File Transfer first.
  pause
  exit /b 1
)
start "" "%~dp0build\rust\release\t27-transfer.exe"
