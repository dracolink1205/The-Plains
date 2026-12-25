@echo off
setlocal EnableExtensions
chcp 65001 >nul

cd /d "%~dp0"

if not exist "app.py" (
  echo [ERREUR] app.py est introuvable.
  echo Place Compiler_La_Plaine.bat a la racine du projet La Plaine.
  pause
  exit /b 1
)
if not exist "templates\" (
  echo [ERREUR] Le dossier templates est introuvable.
  pause
  exit /b 1
)
if not exist "static\" (
  echo [ERREUR] Le dossier static est introuvable.
  pause
  exit /b 1
)

> "_launcher_build.py" echo from app import app
>> "_launcher_build.py" echo if __name__ == "__main__":
>> "_launcher_build.py" echo     app.run(debug=False, use_reloader=False)
if errorlevel 1 goto :error

python -m PyInstaller --noconfirm --clean --onefile --console --name "The_Plains" --add-data "templates;templates" --add-data "static;static" "_launcher_build.py"
set "BUILD_RESULT=%ERRORLEVEL%"

del /q "_launcher_build.py" >nul 2>&1
if not "%BUILD_RESULT%"=="0" goto :error

pause
exit /b 0

:error
echo.
echo [ERREUR] La compilation a echoue. Lis les messages ci-dessus.
del /q "_launcher_build.py" >nul 2>&1
pause
exit /b 1