@echo off
chcp 65001 >nul
echo.
echo ================================================
echo    MorphStudio - GitHub feltoltes
echo ================================================
echo.

cd /d "%~dp0"

echo Ellenorzom a git telepiteset...
git --version >nul 2>&1
if errorlevel 1 (
    echo HIBA: Git nincs telepitve!
    echo Telepites: https://git-scm.com/download/win
    pause
    exit /b 1
)
echo Git OK.
echo.

echo 1. lepest csinalj meg bongeszoben:
echo    Menj ide: https://github.com/new
echo    - Repository name: morphstudio
echo    - NE pipald be a README/gitignore mezot
echo    - Kattints: Create repository
echo.
set /p REPO_URL="GitHub repo URL-je (pl. https://github.com/sanyi1963bp/morphstudio.git): "

if "%REPO_URL%"=="" (
    echo Nem adtal meg URL-t. Kilepes.
    pause
    exit /b 1
)

echo.
echo Regi .git mappa torlese ha van...
if exist ".git" (
    rmdir /s /q ".git"
    echo Torolve.
) else (
    echo Nem volt .git mappa.
)

echo.
echo Git inicializalas...
git init
git branch -M main

echo.
echo Fajlok hozzaadasa...
git add main.py requirements.txt README.md .gitignore github_feltoltes.bat
git add core/
git add gui/
git add utils/

echo.
git status --short

echo.
echo Elso commit...
git commit -m "Initial commit - MorphStudio v0.1"

echo.
echo Remote beallitasa...
git remote add origin %REPO_URL%

echo.
echo Feltoltes GitHub-ra...
echo Ha felhasznalonevet/jelszo ker: a jelszo a Personal Access Token
echo Token: https://github.com/settings/tokens -> repo jog
echo.
git push -u origin main

echo.
echo ================================================
echo    Kesz! Projekt fent van GitHub-on.
echo ================================================
echo.
pause
