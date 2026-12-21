@echo off
rem Prepara l'ambiente e crea dist\StepTrace\StepTrace.exe
python -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python -m pytest -q || exit /b 1
pyinstaller StepTrace.spec --noconfirm
xcopy /E /I /Y esempi dist\StepTrace\esempi >nul
copy /Y "docs\Guida StepTrace.pdf" dist\StepTrace\ >nul
echo.
echo Eseguibile pronto in dist\StepTrace\StepTrace.exe, con le storie di esempio e la guida
