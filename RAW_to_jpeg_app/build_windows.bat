@echo off
setlocal
cd /d "%~dp0"
py -3.12 -m venv .venv || goto fail
call .venv\Scripts\activate.bat || goto fail
python -m pip install -r requirements.txt pyinstaller || goto fail
python -m unittest discover -s tests -v || goto fail
python -m PyInstaller --noconfirm --clean --windowed --onedir --name "RAW to jpeg" --add-data "lumix_profile.json;." --collect-all rawpy --collect-all cv2 main.py || goto fail
echo Built dist\RAW to jpeg\RAW to jpeg.exe
pause
exit /b 0
:fail
echo Build failed. See output above.
pause
exit /b 1
