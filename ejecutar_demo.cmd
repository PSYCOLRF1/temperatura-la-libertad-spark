@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
python "%~dp0scripts\ejecutar_demo.py" %*
if errorlevel 1 (
  echo.
  echo La ejecucion fallo. Puedes abrir Dashboard_Temperatura.html en entrega.
  exit /b 1
)
