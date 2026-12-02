import os
import re
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured


def load_fixed_key(default_file=None):
    key = os.environ.get('PTI_DESKTOP_FIXED_KEY', '').strip()
    key_file = os.environ.get('PTI_DESKTOP_FIXED_KEY_FILE', '').strip() or default_file
    if not key and key_file:
        try:
            with Path(key_file).open(encoding='ascii') as source:
                key = source.read(67).strip()
                if source.read(1):
                    raise ImproperlyConfigured('El archivo privado debe contener una sola clave HMAC.')
        except (OSError, UnicodeError) as error:
            raise ImproperlyConfigured('No se pudo leer el archivo privado de clave HMAC.') from error
        if not key:
            raise ImproperlyConfigured('El archivo privado de clave HMAC está vacío.')
    if key and not re.fullmatch(r'[0-9a-fA-F]{64}', key):
        raise ImproperlyConfigured('PTI_DESKTOP_FIXED_KEY debe tener 64 caracteres hexadecimales.')
    return key
