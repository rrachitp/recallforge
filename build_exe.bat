@echo off
REM Build a standalone Windows app into dist\RecallForge\RecallForge.exe
cd /d "%~dp0"
call .venv\Scripts\activate.bat || (echo Run setup.bat first & exit /b 1)
pip install pyinstaller
pyinstaller --noconfirm --clean --windowed --name RecallForge ^
  --icon assets\icon.ico ^
  --paths src ^
  --collect-submodules recallforge ^
  --collect-data recallforge ^
  --add-data "samples;samples" ^
  --add-data "eval;eval" ^
  launcher.py || exit /b 1
echo.
echo Built: dist\RecallForge\RecallForge.exe
pause
