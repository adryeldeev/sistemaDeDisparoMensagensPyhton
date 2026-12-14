@echo off
rem Comando "disparador": funciona de qualquer pasta, sem ativar o .venv.
rem Exemplos:  disparador --assistido   |   disparador --simular   |   disparador --teste
set PYTHONUTF8=1
"%~dp0.venv\Scripts\python.exe" -u "%~dp0disparador.py" %*
