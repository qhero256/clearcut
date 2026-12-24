@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem ClearCut - una app de Qhero (https://qhero.net)
rem Windows: doble clic. Si el entorno esta listo abre la app; si no, lo prepara
rem core\preparar.ps1. Guardar siempre con CRLF (regla 10 de docs/REGLAS.md).
title ClearCut
set "PYTHONHOME="
set "PYTHONPATH="
set "CC_APP=%~dp0AutoSuite"
set "CC_DATA=%LOCALAPPDATA%\ClearCut"
if defined CLEARCUT_DATA set "CC_DATA=%CLEARCUT_DATA%"
set "CC_PY=%CC_DATA%\venv\Scripts\python.exe"

if not exist "%CC_PY%" goto prepara
"%CC_PY%" -c "pass" >nul 2>&1
if not errorlevel 1 goto abre

:prepara
echo.
echo   Preparando ClearCut. Solo pasa la primera vez y tarda unos minutos.
echo   Se abrira sola al terminar.
echo.
echo   Getting ClearCut ready. This happens only once and takes a few minutes.
echo   It will open by itself when done.
echo.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0AutoSuite\core\preparar.ps1"
if errorlevel 1 exit /b 1

:abre
start "" "%CC_DATA%\venv\Scripts\pythonw.exe" "%CC_APP%\main.py" %*
exit /b 0
