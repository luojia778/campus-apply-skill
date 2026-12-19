@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "NoDefaultCurrentDirectoryInExePath=1"
py -3 -I -B -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  py -3 -I -B -X utf8 "%~dp0scripts\setup_skill.py" --gui
  if errorlevel 1 pause
  exit /b
)
python -I -B -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  python -I -B -X utf8 "%~dp0scripts\setup_skill.py" --gui
  if errorlevel 1 pause
  exit /b
)
chcp 65001 >nul
echo 请先从 https://www.python.org/downloads/windows/ 安装 Python 3.10 或更新版本，勾选 Tcl/Tk 和启动器。只需安装给当前用户。然后重新双击此文件。
pause
exit /b 2
