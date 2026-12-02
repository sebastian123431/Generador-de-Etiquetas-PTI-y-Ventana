@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1

set "PTI_PYTHON="
for %%P in (entorno-web entorno .venv) do if not defined PTI_PYTHON if exist "%%P\Scripts\python.exe" set "PTI_PYTHON=%%P\Scripts\python.exe"
if not defined PTI_PYTHON (
    echo No se encontro el entorno Python del proyecto.
    goto :error
)

if not defined DJANGO_DB_PATH set "DJANGO_DB_PATH=%CD%\db.sqlite3"
if not exist "%DJANGO_DB_PATH%" (
    echo No se encontro la base de Django. Coloca db.sqlite3 junto al BAT o configura DJANGO_DB_PATH.
    goto :error
)

if defined PTI_DESKTOP_FIXED_KEY goto :clave_lista
if not defined PTI_DESKTOP_FIXED_KEY_FILE (
    if exist "%CD%\pti-clave-fija.txt" (
        set "PTI_DESKTOP_FIXED_KEY_FILE=%CD%\pti-clave-fija.txt"
    ) else (
        echo No se encontro pti-clave-fija.txt en la raiz del proyecto Django ^(%CD%^).
        goto :error
    )
)
if not exist "%PTI_DESKTOP_FIXED_KEY_FILE%" (
    echo No se encontro el archivo de clave fija en: %PTI_DESKTOP_FIXED_KEY_FILE%
    goto :error
)

:clave_lista
set "DJANGO_SETTINGS_MODULE=generador_etiquetas.settings"
"%PTI_PYTHON%" manage.py migrate --check || goto :error
echo Iniciando Django en http://192.168.3.30:8000/
"%PTI_PYTHON%" manage.py runserver 192.168.3.30:8000 || goto :error
exit /b 0

:error
echo Revisa el mensaje anterior y la guia DESPLIEGUE.md.
pause
exit /b 1
