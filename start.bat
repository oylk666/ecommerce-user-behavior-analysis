@echo off
rem Double-click on Windows: installs what is needed once, then starts the dashboard.
cd /d "%~dp0"
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is needed: https://www.python.org/downloads/
  pause
  exit /b 1
)
fc /b requirements.txt .venv\installed.txt >nul 2>nul
if errorlevel 1 (
  echo First run: installing packages, this takes a few minutes...
  py -3 -m venv .venv
  .venv\Scripts\python -m pip install --quiet --disable-pip-version-check -r requirements.txt || .venv\Scripts\python -m pip install --quiet --disable-pip-version-check -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
  if errorlevel 1 (
    echo Installation failed. Check the network and try again.
    pause
    exit /b 1
  )
  copy /y requirements.txt .venv\installed.txt >nul
)
.venv\Scripts\python -m ecom serve %*
pause
