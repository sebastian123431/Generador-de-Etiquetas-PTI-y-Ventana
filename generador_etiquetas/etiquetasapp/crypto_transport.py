"""Transporte criptográfico y handshake anti-replay para clientes WinForms.

Provee:
- Desafío stateless anti-DoS (``GET /api/auth/challenge/``) con persistencia de nonces consumidos en BD.
- Firma HMAC-SHA256 por petición (``X-PTI-Install``, ``X-PTI-Nonce``, ``X-PTI-Timestamp``, ``X-PTI-Signature``).
- Cifrado Encrypt-then-MAC (``AES-256-CBC`` + ``HMAC-SHA256`` + Gzip opcional) vinculado al nonce y código HTTP.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import os
import struct
import time
from uuid import UUID

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils.cache import add_never_cache_headers

from .models import ConsumedNonce

CHALLENGE_TTL_SECONDS = 60
ENC_MEDIA_TYPE = 'application/vnd.pti.enc+json'
ENC_VERSION = 'v1'
ENC_ALGORITHM = 'A256CBC-HS256'
GZIP_THRESHOLD_BYTES = 512


def get_crypto_keys() -> dict[str, str]:
    """Retorna el diccionario {uuid_lower: hex_64} de llaves simétricas configuradas."""
    raw = getattr(settings, 'PTI_DESKTOP_CRYPTO_KEYS', None)
    if not isinstance(raw, dict):
        return {}
    return raw


def get_master_key(installation_uuid: str) -> bytes | None:
    """Obtiene la llave maestra de 32 bytes para una instalación, o None si no existe."""
    try:
        installation = str(UUID(installation_uuid))
    except (ValueError, AttributeError, TypeError):
        return None
    fixed_key = getattr(settings, 'PTI_DESKTOP_FIXED_KEY', '')
    hex_key = fixed_key or get_crypto_keys().get(installation)
    if not isinstance(hex_key, str) or len(hex_key) != 64:
        return None
    try:
        key = bytes.fromhex(hex_key)
    except ValueError:
        return None
    if len(key) != 32:
        return None
    return derive_installation_key(key, installation) if fixed_key else key


def derive_installation_key(fixed_key: bytes, installation: str) -> bytes:
    """Vincula criptográficamente la instalación sin emitir ni persistir otra clave."""
    return hmac.new(fixed_key, f'pti-install-v1:{installation}'.encode('ascii'), hashlib.sha256).digest()


def derive_keys(master_key: bytes) -> tuple[bytes, bytes, bytes]:
    """Deriva llaves independientes de dominio separado: (k_auth, k_enc, k_mac)."""
    k_auth = hmac.new(master_key, b'pti-v1-auth', hashlib.sha256).digest()
    k_enc = hmac.new(master_key, b'pti-v1-enc', hashlib.sha256).digest()
    k_mac = hmac.new(master_key, b'pti-v1-mac', hashlib.sha256).digest()
    return k_auth, k_enc, k_mac


def _server_challenge_key() -> bytes:
    secret = (getattr(settings, 'SECRET_KEY', '') or '').encode('utf-8')
    return hashlib.sha256(secret + b'|pti-challenge-v1').digest()


def create_challenge(now: int | None = None) -> dict[str, object]:
    """Genera un nonce stateless firmado por el servidor con TTL de 60 segundos."""
    epoch = int(time.time()) if now is None else int(now)
    ts_bytes = struct.pack('>Q', epoch)
    rand_bytes = os.urandom(12)
    payload = ts_bytes + rand_bytes
    sig = hmac.new(_server_challenge_key(), payload, hashlib.sha256).digest()
    nonce = base64.urlsafe_b64encode(payload + sig).decode('ascii')
    return {
        'nonce': nonce,
        'server_time_utc': epoch,
        'ttl': CHALLENGE_TTL_SECONDS,
    }


def verify_and_consume_nonce(
    installation_uuid: str,
    nonce: str,
    req_timestamp: int,
    now: int | None = None,
) -> bool:
    """Valida firma stateless del nonce, ventana de tiempo y unicidad persistente en BD."""
    if not nonce or len(nonce) > 128:
        return False
    try:
        raw = base64.urlsafe_b64decode(nonce.encode('ascii'))
    except Exception:
        return False
    if len(raw) != 52:
        return False

    payload, sig = raw[:20], raw[20:]
    expected_sig = hmac.new(_server_challenge_key(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected_sig):
        return False

    (nonce_ts,) = struct.unpack('>Q', payload[:8])
    epoch = int(time.time()) if now is None else int(now)
    if abs(epoch - nonce_ts) > CHALLENGE_TTL_SECONDS:
        return False
    if abs(epoch - req_timestamp) > CHALLENGE_TTL_SECONDS:
        return False

    nonce_hash = hashlib.sha256(f'{installation_uuid.lower()}|{nonce}'.encode('utf-8')).hexdigest()
    expires_at = nonce_ts + CHALLENGE_TTL_SECONDS
    try:
        with transaction.atomic():
            ConsumedNonce.objects.filter(expires_at__lt=epoch).delete()
            ConsumedNonce.objects.create(nonce_hash=nonce_hash, expires_at=expires_at)
    except IntegrityError:
        return False
    return True


def compute_request_signature(
    k_auth: bytes,
    nonce: str,
    timestamp: int,
    method: str,
    path_with_query: str,
    body: bytes,
) -> str:
    """Calcula HMAC-SHA256 hex sobre el resumen canónico de la petición."""
    body_hash = hashlib.sha256(body).hexdigest()
    canonical = f'{nonce}|{timestamp}|{method.upper()}|{path_with_query}|{body_hash}'
    return hmac.new(k_auth, canonical.encode('utf-8'), hashlib.sha256).hexdigest()


def verify_hmac_headers(
    headers: dict[str, str],
    method: str,
    path_with_query: str,
    body: bytes,
    now: int | None = None,
) -> tuple[UUID | None, bytes | None, str | None, str | None]:
    """Verifica cabeceras X-PTI-*. Retorna (UUID, master_key, nonce, error_detail)."""
    lower_headers = {k.lower(): v for k, v in headers.items()}
    install_raw = (lower_headers.get('x-pti-install') or '').strip()
    nonce = (lower_headers.get('x-pti-nonce') or '').strip()
    ts_raw = (lower_headers.get('x-pti-timestamp') or '').strip()
    signature = (lower_headers.get('x-pti-signature') or '').strip().lower()

    if not install_raw or not nonce or not ts_raw or not signature:
        return None, None, None, 'Faltan cabeceras de autenticación HMAC.'

    try:
        install_uuid = UUID(install_raw)
        req_ts = int(ts_raw)
    except (ValueError, TypeError):
        return None, None, None, 'Cabeceras de instalación o timestamp inválidas.'

    master_key = get_master_key(str(install_uuid))
    if master_key is None:
        return None, None, None, 'Instalación sin llave criptográfica registrada.'

    k_auth, _, _ = derive_keys(master_key)
    expected_sig = compute_request_signature(k_auth, nonce, req_ts, method, path_with_query, body)
    if not hmac.compare_digest(signature, expected_sig):
        return None, None, None, 'Firma HMAC inválida.'

    if not verify_and_consume_nonce(str(install_uuid), nonce, req_ts, now=now):
        return None, None, None, 'Nonce expirado o reutilizado.'

    return install_uuid, master_key, nonce, None


def _build_header_meta(comp: str, nonce: str, http_status: int) -> bytes:
    return f'v1|{ENC_ALGORITHM}|{comp}|{nonce}|{int(http_status)}'.encode('ascii')


def encrypt_payload(
    master_key: bytes,
    plaintext: bytes,
    compress_threshold: int = GZIP_THRESHOLD_BYTES,
    nonce: str = '',
    http_status: int = 0,
) -> bytes:
    """Cifra un payload JSON con Gzip opcional + AES-256-CBC + HMAC-SHA256 vinculado a nonce y estado."""
    _, k_enc, k_mac = derive_keys(master_key)
    if len(plaintext) > compress_threshold:
        data = gzip.compress(plaintext)
        comp = 'gzip'
    else:
        data = plaintext
        comp = 'none'

    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    iv = os.urandom(16)
    cipher = Cipher(algorithms.AES(k_enc), modes.CBC(iv))
    encryptor = cipher.encryptor()
    ct = encryptor.update(padded) + encryptor.finalize()

    header_meta = _build_header_meta(comp, nonce, http_status)
    tag = hmac.new(k_mac, header_meta + iv + ct, hashlib.sha256).digest()

    envelope = {
        'v': 1,
        'alg': ENC_ALGORITHM,
        'comp': comp,
        'iv': base64.b64encode(iv).decode('ascii'),
        'ct': base64.b64encode(ct).decode('ascii'),
        'tag': base64.b64encode(tag).decode('ascii'),
    }
    return json.dumps(envelope, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def decrypt_payload(
    master_key: bytes,
    envelope_bytes: bytes,
    nonce: str = '',
    http_status: int = 0,
) -> bytes:
    """Verifica el MAC en tiempo constante (con nonce y estado) y descifra el sobre."""
    try:
        envelope = json.loads(envelope_bytes.decode('utf-8'))
    except Exception as exc:
        raise ValueError('Sobre cifrado no es JSON válido.') from exc

    if not isinstance(envelope, dict):
        raise ValueError('Sobre cifrado inválido.')
    if envelope.get('v') != 1 or envelope.get('alg') != ENC_ALGORITHM:
        raise ValueError('Versión o algoritmo de cifrado no soportado.')

    comp = envelope.get('comp')
    if comp not in ('none', 'gzip'):
        raise ValueError('Modo de compresión no soportado.')

    try:
        iv = base64.b64decode(envelope['iv'], validate=True)
        ct = base64.b64decode(envelope['ct'], validate=True)
        tag = base64.b64decode(envelope['tag'], validate=True)
    except Exception as exc:
        raise ValueError('Campos Base64 inválidos en sobre cifrado.') from exc

    if len(iv) != 16 or len(ct) == 0 or len(ct) % 16 != 0 or len(tag) != 32:
        raise ValueError('Longitudes inválidas en sobre cifrado.')

    _, k_enc, k_mac = derive_keys(master_key)
    header_meta = _build_header_meta(comp, nonce, http_status)
    expected_tag = hmac.new(k_mac, header_meta + iv + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError('Etiqueta HMAC inválida.')

    cipher = Cipher(algorithms.AES(k_enc), modes.CBC(iv))
    decryptor = cipher.decryptor()
    padded = decryptor.update(ct) + decryptor.finalize()
    unpadder = sym_padding.PKCS7(128).unpadder()
    data = unpadder.update(padded) + unpadder.finalize()

    if comp == 'gzip':
        return gzip.decompress(data)
    return data


def auth_challenge(request):
    """Endpoint stateless GET /api/auth/challenge/ para obtener nonce firmado."""
    if request.method not in ('GET', 'HEAD'):
        response = JsonResponse({'detail': 'Método no permitido.'}, status=405)
    else:
        response = JsonResponse(create_challenge())
    add_never_cache_headers(response)
    return response


def reset_replay_cache_for_tests() -> None:
    """Limpia los nonces consumidos en pruebas unitarias."""
    ConsumedNonce.objects.all().delete()
