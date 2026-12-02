# Primera publicación del portal

El perfil `generador_etiquetas.settings_production` publica el portal para usuarios con cuenta. WinForms usa HTTPS y WSS con una credencial distinta por instalación. Cada cuenta del portal puede usar y editar los catálogos. Reserva las cuentas de administración para quienes gestionan usuarios, temporadas y mensajes.

## Preparar Windows

Usa un equipo Windows que pueda quedar encendido, con **Python 3.14.10 de 64 bits**, .NET Framework 4.7.2 o posterior y las fuentes Arial e Impact. Copia el código del portal y el motor compilado `motor_pti/bin/MotorPti.exe`. Si vas a compilarlo en el servidor, sigue el [README del motor](motor_pti/README.md). Conserva los respaldos y la base operativa de la red interna fuera de la carpeta de publicación. [Descarga oficial de Python 3.14.10](https://www.python.org/downloads/release/python-31410/)

Abre PowerShell en la carpeta de `manage.py` y crea un entorno virtual nuevo. `requirements-web.txt` incluye los requisitos base y usa las versiones de `constraints-web.txt` para las dependencias indirectas. Ejecuta los pasos en este orden y detente si aparece un error.

```powershell
py -3.14 --version
py -3.14 -m venv entorno-web
$python = '.\entorno-web\Scripts\python.exe'
& $python --version
& $python -m pip install -r requirements-web.txt
& $python -m pip check
& .\motor_pti\bin\MotorPti.exe --ping
```

## Configurar el portal

Reemplaza la IP de ejemplo por la IP pública fija y ajusta la ruta de la base. La carpeta de datos debe existir y permitir escritura a la cuenta que ejecuta Uvicorn. Usa una base aparte para la web. Si necesitas iniciar con los catálogos existentes, haz una copia consistente y autorizada de SQLite y revisa las cuentas y los datos antes de publicarla. Guarda `DJANGO_SECRET_KEY` como secreto del servicio. Genera una vez una clave aleatoria con `& $python -c 'import secrets; print(secrets.token_urlsafe(64))'` y conserva esa misma clave al reiniciar.

```powershell
$env:DJANGO_SETTINGS_MODULE = 'generador_etiquetas.settings_production'
$env:PTI_PUBLIC_IP = '203.0.113.25'
$env:DJANGO_ALLOWED_HOSTS = $env:PTI_PUBLIC_IP
$env:DJANGO_DB_PATH = 'C:\Etiquetas\datos\portal.sqlite3'
```

Con `DJANGO_SECRET_KEY` ya cargada, ejecuta estos comandos en orden.

```powershell
& $python manage.py check --deploy
& $python manage.py migrate --noinput
& $python manage.py collectstatic --noinput
```

Para una base nueva, crea el primer administrador con `& $python manage.py createsuperuser`. Carga los catálogos y crea una cuenta individual por operador desde el administrador.

El perfil envía HSTS con una vigencia de una hora. La precarga de HSTS en navegadores y su extensión a subdominios quedan desactivadas. Django informa esto como `security.W005` y `security.W021`.

## Dar acceso a WinForms

Ejecuta este comando una vez por instalación desde un entorno privado. Imprime una credencial para el equipo y una entrada JSON con su huella para el servidor. Entrega la credencial solo al operador correspondiente. Mantén la entrada JSON en `PTI_DESKTOP_TOKEN_HASHES` en el entorno del servicio. Para varios equipos, reúne las entradas en un mismo objeto JSON separado por comas.

```powershell
& $python -c 'import hashlib, json, secrets, uuid; i=str(uuid.uuid4()); k=secrets.token_hex(32); print(i+chr(46)+k); print(json.dumps({i:hashlib.sha256(k.encode()).hexdigest()}))'
```

El portal habilita la API y las notificaciones cuando hay instalaciones registradas. Cada credencial permite descargar el catálogo, recibir avisos y reportar actividad y lecturas de su propia instalación. Para revocar acceso, elimina el UUID del objeto JSON y reinicia el servicio. Para rotar una credencial conservando su historial, vuelve a calcular la huella con un secreto aleatorio nuevo y el mismo UUID.

Distribuye la compilación `Release` de WinForms con sus DLL y `Iniciar-WinFormsWeb.ps1`. En la primera conexión, abre PowerShell en esa carpeta, ejecuta lo siguiente y pega la credencial en el campo que se abrirá. Windows protege la credencial para el usuario de esa cuenta.

```powershell
.\Iniciar-WinFormsWeb.ps1 -Servidor 'https://203.0.113.25' -Configurar
```

En los siguientes inicios usa `.\Iniciar-WinFormsWeb.ps1`. Al abrir el ejecutable directamente, WinForms sigue usando su configuración local habitual.

## Servir por HTTPS

Inicia Uvicorn en el mismo equipo que el proxy HTTPS. Conserva el puerto 8000 en `127.0.0.1`. El proxy debe reemplazar los encabezados `X-Forwarded-Proto` y `X-Forwarded-For` que vengan del visitante. Uvicorn establece el esquema y la IP que ve Django a partir del proxy autorizado. Usa un solo proceso para compartir las notificaciones del catálogo entre el portal y WinForms. [Cabeceras de proxy en Uvicorn](https://uvicorn.dev/deployment/#proxies-and-forwarded-headers)

```powershell
& $python -m uvicorn generador_etiquetas.asgi:application --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1 --lifespan off --ws websockets-sansio --ws-max-size 65536
```

Para publicar sin dominio usa Caddy 2.11 actualizado y `Caddyfile.ip`. Inicia Caddy en otra ventana de PowerShell desde la carpeta de `manage.py`, con `PTI_PUBLIC_IP` configurada también en esa ventana. Permite TCP 80 y 443 hacia Caddy en el firewall y, si hay un router delante del servidor, reenvía esos puertos al servidor Windows. Caddy solicita y renueva automáticamente un certificado público de Let's Encrypt para la IP. El certificado de IP dura aproximadamente seis días, así que Caddy debe quedar en ejecución con su almacenamiento persistente. Espera a que el certificado sea válido antes de conectar los equipos. [Certificados de IP de Let's Encrypt](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability) · [Configuración TLS de Caddy](https://caddyserver.com/docs/caddyfile/directives/tls)

```powershell
caddy validate --config Caddyfile.ip --adapter caddyfile
caddy run --config Caddyfile.ip --adapter caddyfile
```

Cuando tengas DNS, crea un registro A que apunte a la misma IP, agrega el dominio exacto a `DJANGO_ALLOWED_HOSTS` y configura el sitio de Caddy con el nombre nuevo. Los equipos pueden conservar su credencial y volver a ejecutar `Iniciar-WinFormsWeb.ps1 -Configurar` con la URL del dominio.

```caddyfile
etiquetas.tu-dominio.cl {
    request_body {
        max_size 2MB
    }
    handle_path /static/* {
        root * ./staticfiles
        file_server
    }
    handle {
        reverse_proxy 127.0.0.1:8000
    }
}
```

Configura el inicio automático de los dos procesos en Windows con las variables y el directorio de trabajo del portal. Mantén las copias de la base fuera de la carpeta pública y comprueba que puedas restaurarlas.

## Actualizar el servidor de respaldo

1. Prepara una copia consistente de la base SQLite del respaldo y conserva el código anterior. Extrae el paquete en una carpeta nueva. Usa el `DJANGO_DB_PATH` de la base de pruebas del respaldo y conserva en el servicio `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` y las credenciales provisionadas. Para Funnel o Caddy, conserva `DJANGO_FORCE_HTTPS=1` y el comando Uvicorn detrás del proxy de la sección anterior.
2. Con el servicio de esa base detenido, ejecuta `manage.py check --deploy`, `manage.py migrate --noinput` y `manage.py collectstatic --noinput` con el entorno del respaldo. Comprueba que `manage.py showmigrations etiquetasapp` marque `0036_consumed_nonce` como aplicada. Arranca el portal desde la carpeta nueva.
3. Prueba primero con un PC. Los clientes que usan HMAC necesitan el `.exe` y el servidor de la misma actualización. Conserva la base de escritorio y la cola local de actividad al actualizar el binario. Configura la clave fija siguiendo la sección de arranque en LAN. Para un listener HTTP directo de prueba en LAN, configura `DJANGO_FORCE_HTTPS=0` y ejecuta Uvicorn con `--no-proxy-headers`. Mantén el portal expuesto a usuarios detrás de HTTPS.
4. Verifica el inicio de sesión, las vistas PTI, Ventana Uva y Ventana Cítricos, una sincronización completa y la recepción de avisos. Si el respaldo debe retroceder, vuelve a ejecutar la carpeta anterior con su configuración y utiliza la copia consistente de la base si necesitas restaurar su estado anterior.

## Arranque de prueba en 192.168.3.30:8000

Para una prueba manual en el PC de desarrollo, activa `entorno` y ejecuta `python manage.py runserver 192.168.1.167:8001`.

En el servidor Windows que tiene asignada `192.168.3.30`, `Iniciar-Servidor-LAN.bat` usa el entorno instalado y ejecuta `manage.py runserver 192.168.3.30:8000`. Coloca la base preparada `db.sqlite3` junto al `.bat` o indica su ubicación con `DJANGO_DB_PATH`. Si faltan migraciones, ejecuta `manage.py migrate --noinput` con esa misma base. El servidor del `.bat` usa HTTP y está destinado a la prueba. Para publicar el portal web utiliza HTTPS con Uvicorn y el proxy de confianza de esta guía. [Servidor de desarrollo de Django](https://docs.djangoproject.com/en/5.2/ref/django-admin/#runserver)

### Arrancar con el paquete privado

1. Copia `Servidor` al equipo con `192.168.3.30` y ejecuta `Iniciar-Servidor-LAN.bat`. En el primer inicio, el `.bat` usa `pti-clave-fija.txt` para guardar la clave en el perfil de la cuenta del servidor. También se admite `PTI_DESKTOP_FIXED_KEY` o `PTI_DESKTOP_FIXED_KEY_FILE` para un servidor que ya tenga esa configuración. Mantén la cuenta del servicio y su ruta privada al reiniciar.
2. Copia `WinForms` al PC y abre directamente `Generador de Etiquetas PTI y Ventana.exe`. En el primer arranque el programa importa `pti-clave-fija.txt`, guarda la clave con DPAPI en `%LOCALAPPDATA%\GeneradorEtiquetas\conexion-fija.json` y conserva un UUID para la instalación. Los siguientes arranques usan la configuración del perfil de Windows.
3. El paquete privado y `pti-clave-fija.txt` deben viajar por un medio privado, porque permiten acceso a la API. Una vez importada la clave, retira el `pti-clave-fija.txt` de las carpetas de trabajo transferidas y conserva la copia de transferencia en una ubicación privada. Si se filtra, reemplaza la clave en Django y los PCs del entorno mediante una rotación coordinada.

WinForms verifica primero la API en `http://192.168.3.30:8000` y, si esa ruta falla, en `http://200.54.219.18:8000`. La ruta pública requiere HMAC y que el puerto TCP 8000 remita al mismo servidor por NAT y firewall. El acceso web de usuarios sigue usando HTTPS. Si se abre el `.exe` directamente sin configurar el transporte, WinForms usa el catálogo local y los envíos quedan pendientes.

Cada descarga del catálogo se comprueba y aplica desde una sola ruta. Si se pierde la conexión durante la descarga, WinForms conserva el catálogo local y la siguiente sincronización vuelve a elegir la ruta disponible. Los reportes POST pendientes permanecen en el equipo si pierden la conexión antes de recibir confirmación.

## Verificar desde fuera de la red

Abre la IP o el dominio desde otra red. Comprueba la redirección a HTTPS, el certificado y el inicio de sesión. Descarga una etiqueta de cada tipo y valida una impresión. `/api/` debe devolver 401 sin credencial cuando WinForms está habilitado. En un cliente remoto provisionado, sincroniza el catálogo, genera una etiqueta y publica un aviso desde el portal para comprobar que llega al cliente y que se puede marcar como leído.

[Guía de despliegue de Django](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/) · [Uvicorn detrás de un proxy](https://uvicorn.dev/deployment/#proxies-and-forwarded-headers) · [HTTPS automático con Caddy](https://caddyserver.com/docs/automatic-https)
