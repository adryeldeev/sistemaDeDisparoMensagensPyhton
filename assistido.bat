@echo off
rem Duplo clique: abre o modo assistido (o script escreve, voce aperta Enter no WhatsApp).
cd /d "%~dp0"
set PYTHONUTF8=1
".venv\Scripts\python.exe" -u disparador.py --assistido %*
echo.
pause
