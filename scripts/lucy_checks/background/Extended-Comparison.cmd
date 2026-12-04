@echo off
setlocal DisableDelayedExpansion
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0Start-Lucy-Test.ps1" -Mode both -Rounds 3
if errorlevel 1 (
  echo Could not open the test or its results folder. Read the message above.
  pause
  exit /b 1
)
