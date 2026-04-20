@echo off
chcp 65001 >nul
echo.
echo ================================================
echo    MorphStudio v0.2 – feltoltes GitHub-ra
echo ================================================
echo.

cd /d "%~dp0"

echo Commit log (ellenorzes):
git log --oneline -3
echo.

echo Feltoltes main ag...
git push origin main
if errorlevel 1 (
    echo.
    echo HIBA a pusholanal. Ha tokent ker, add meg a Personal Access Tokent.
    echo Token letrehozas: https://github.com/settings/tokens  (repo jog kell)
    pause
    exit /b 1
)

echo.
echo Tag (v0.2) feltoltes...
git push origin v0.2
if errorlevel 1 (
    echo HIBA a tag feltoltesnel.
    pause
    exit /b 1
)

echo.
echo ================================================
echo    Kesz! v0.2 fent van GitHub-on.
echo    A taget megtalalod a Releases / Tags fülön.
echo ================================================
echo.
pause
