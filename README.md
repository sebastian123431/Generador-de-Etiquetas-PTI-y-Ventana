# Generador de Etiquetas PTI y Ventana

Este repositorio reúne el [programa de escritorio WinForms](<Generador de Etiquetas PTI y Ventana.sln>) y el [portal Django](generador_etiquetas/). El portal usa [MotorPti](generador_etiquetas/motor_pti/README.md) para generar las imágenes de etiquetas PTI, Ventana Uva y Ventana Cítricos.

## Portal Django en Windows

Desde la raíz del repositorio, instala las dependencias con Python 3.11 y compila MotorPti con el SDK de .NET y las referencias de .NET Framework 4.7.2.

```powershell
cd .\generador_etiquetas
py -3.11 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
dotnet build .\motor_pti\MotorPti.csproj -c Release -o .\motor_pti\bin
.\motor_pti\bin\MotorPti.exe --ping
& $python manage.py check
& $python manage.py migrate
& $python manage.py createsuperuser
& $python manage.py runserver 127.0.0.1:8001
```

Abre [el portal local](http://127.0.0.1:8001/) e inicia sesión con el usuario que creaste. Para utilizar los catálogos y usuarios de una instalación existente, sigue la [guía de instalación en Windows](generador_etiquetas/INSTALAR_EN_WINDOWS.txt). La [guía de despliegue](generador_etiquetas/DESPLIEGUE.md) describe la configuración del servidor y la conexión con WinForms.

## Programa de escritorio WinForms

Abre la solución `Generador de Etiquetas PTI y Ventana.sln` en Visual Studio con la carga de trabajo de escritorio .NET y las referencias de .NET Framework 4.7.2. Restaura los paquetes NuGet y compila en Release. También puedes ejecutar estos comandos desde la consola de desarrollador de Visual Studio, en la raíz del repositorio.

```powershell
.\nuget.exe restore '.\Generador de Etiquetas PTI y Ventana.sln'
msbuild '.\Generador de Etiquetas PTI y Ventana.sln' /p:Configuration=Release
```

El ejecutable compilado queda en `bin\Release\Generador de Etiquetas PTI y Ventana.exe`.
