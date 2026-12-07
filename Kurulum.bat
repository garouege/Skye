@echo off
rem Skye kurulum yardimcisi: neyin kurulu oldugunu gosterir, eksikleri sorarak kurar.
start "" powershell -NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File "%~dp0app\kurulum.ps1"
