@echo off
rem Usado pelo Agendador de Tarefas do Windows. A planilha vem de PLANILHA no .env.
cd /d "%~dp0"
set PYTHONUTF8=1
".venv\Scripts\python.exe" -u disparador.py >> disparo.log 2>&1
