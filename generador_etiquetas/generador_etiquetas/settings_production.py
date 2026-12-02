import json
import os
import re
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .desktop_transport_settings import load_fixed_key
from .settings import *

DEBUG = False

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '')
if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5 or SECRET_KEY.startswith('django-insecure-'):
    raise ImproperlyConfigured('Configura DJANGO_SECRET_KEY con una clave aleatoria de al menos 50 caracteres.')

ALLOWED_HOSTS = [host.strip().lower() for host in os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',') if host.strip()]
if not ALLOWED_HOSTS or any(not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)*', host) for host in ALLOWED_HOSTS):
    raise ImproperlyConfigured('Configura DJANGO_ALLOWED_HOSTS con los dominios exactos, separados por comas.')

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',')
    if origin.strip()
] or [f'https://{host}' for host in ALLOWED_HOSTS]

db_path = Path(os.environ.get('DJANGO_DB_PATH', '')).expanduser()
if not db_path.is_absolute():
    raise ImproperlyConfigured('Configura DJANGO_DB_PATH con la ruta absoluta de la base del portal público.')
DATABASES = {'default': {**DATABASES['default'], 'NAME': db_path}}

try:
    DESKTOP_TOKEN_HASHES = json.loads(os.environ.get('PTI_DESKTOP_TOKEN_HASHES', '{}'))
    if not isinstance(DESKTOP_TOKEN_HASHES, dict) or any(
        not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', installation)
        or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)
        for installation, digest in DESKTOP_TOKEN_HASHES.items()
    ):
        raise ValueError
except ValueError as error:
    raise ImproperlyConfigured('PTI_DESKTOP_TOKEN_HASHES debe asociar UUID de instalación a hashes SHA-256.') from error

try:
    PTI_DESKTOP_CRYPTO_KEYS = json.loads(os.environ.get('PTI_DESKTOP_CRYPTO_KEYS', '{}'))
    if not isinstance(PTI_DESKTOP_CRYPTO_KEYS, dict) or any(
        not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', installation)
        or not isinstance(hex_key, str) or not re.fullmatch(r'[0-9a-f]{64}', hex_key, re.IGNORECASE)
        for installation, hex_key in PTI_DESKTOP_CRYPTO_KEYS.items()
    ):
        raise ValueError
    PTI_DESKTOP_CRYPTO_KEYS = {k.lower(): v.lower() for k, v in PTI_DESKTOP_CRYPTO_KEYS.items()}
except ValueError as error:
    raise ImproperlyConfigured('PTI_DESKTOP_CRYPTO_KEYS debe asociar UUID de instalación a llaves hexadecimales de 256 bits.') from error

PTI_DESKTOP_FIXED_KEY = load_fixed_key()

ENABLE_DESKTOP_SYNC = bool(DESKTOP_TOKEN_HASHES or PTI_DESKTOP_CRYPTO_KEYS or PTI_DESKTOP_FIXED_KEY)

DJANGO_FORCE_HTTPS = os.environ.get('DJANGO_FORCE_HTTPS', '1').strip().lower() in ('1', 'true', 'yes')
# Uvicorn fija el esquema ASGI a partir de la conexión y de los proxies autorizados.
SECURE_PROXY_SSL_HEADER = None
SECURE_SSL_REDIRECT = DJANGO_FORCE_HTTPS
SECURE_HSTS_SECONDS = 3600 if DJANGO_FORCE_HTTPS else 0
SESSION_COOKIE_SECURE = DJANGO_FORCE_HTTPS
CSRF_COOKIE_SECURE = DJANGO_FORCE_HTTPS

STATIC_ROOT = Path(os.environ.get('DJANGO_STATIC_ROOT') or BASE_DIR / 'staticfiles')
WHITENOISE_USE_FINDERS = False
WHITENOISE_AUTOREFRESH = False

INSTALLED_APPS = [*INSTALLED_APPS, 'axes']
MIDDLEWARE = [*MIDDLEWARE, 'axes.middleware.AxesMiddleware']
if ENABLE_DESKTOP_SYNC:
    MIDDLEWARE.insert(1, 'etiquetasapp.desktop_auth.DesktopApiMiddleware')
AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]
AXES_FAILURE_LIMIT = 10
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [['username', 'ip_address']]
AXES_RESET_ON_SUCCESS = True


def _client_ip(request):
    return request.META.get('REMOTE_ADDR')


AXES_CLIENT_IP_CALLABLE = _client_ip
