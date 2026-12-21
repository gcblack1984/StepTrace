@echo off
rem Crea il pacchetto MSIX per il Microsoft Store. Opzioni: -FirmaDiProva -UsaIdentitaDiProva -SaltaCompilazione
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "store\build_msix.ps1" %*
pause
