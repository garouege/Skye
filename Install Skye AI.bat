@echo off
chcp 65001 >nul
title Skye - Zeka Kurulumu
echo === Skye icin yerel dil modeli kuruluyor ===
where ollama >nul 2>nul
if errorlevel 1 (
  echo Ollama kuruluyor...
  winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
  if errorlevel 1 (
    echo Otomatik kurulum olmadi. https://ollama.com/download adresinden elle kur, sonra bu dosyayi tekrar calistir.
    pause
    exit /b 1
  )
  set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Ollama"
)
echo Model indiriliyor (yaklasik 6 GB, biraz surebilir)...
ollama pull qwen3-vl:8b-instruct
if errorlevel 1 (
  echo qwen3-vl indirilemedi, daha kucuk gemma3:4b deneniyor...
  ollama pull gemma3:4b
)
echo.
echo Test:
ollama run qwen3-vl:8b-instruct "Kendini tek cumleyle Turkce tanit."
echo.
echo Bitti! Simdi Skye'i yeniden baslat.
pause
