@echo off
chcp 65001 >nul
title ymshNokta installieren
if not exist "%~dp0app\main.py" (
  echo Bitte zuerst die ZIP-Datei entpacken und dann Installieren.bat im entpackten Ordner starten.
  pause & exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0dateien\installieren.ps1"
pause
