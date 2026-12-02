import hashlib
import hmac
import re
from uuid import UUID

from django.conf import settings
from django.http import JsonResponse
from django.utils.cache import add_never_cache_headers

from .crypto_transport import (
    ENC_MEDIA_TYPE,
    ENC_VERSION,
    decrypt_payload,
    encrypt_payload,
    verify_hmac_headers,
)


TOKEN_PATTERN = re.compile(r'Bearer ([0-9a-f-]{36})\.([0-9a-f]{64})', re.IGNORECASE | re.ASCII)
REPORT_PATHS = {'/api/pti/estado-instalacion/', '/api/catalogo/marcar-leido/'}
CHALLENGE_PATH = '/api/auth/challenge/'


def desktop_installation(authorization):
    match = TOKEN_PATTERN.fullmatch(authorization)
    if match is None:
        return None
    installation, secret = match.groups()
    hashes = getattr(settings, 'DESKTOP_TOKEN_HASHES', None) or {}
    digest = hashes.get(installation.lower())
    if digest and hmac.compare_digest(hashlib.sha256(secret.encode('ascii')).hexdigest(), digest):
        return UUID(installation)
    return None


def _wants_encrypted_response(request) -> bool:
    if request.headers.get('X-PTI-Accept-Enc', '').strip().lower() == ENC_VERSION:
        return True
    return ENC_MEDIA_TYPE in request.headers.get('Accept', '')


def _encrypt_json_response(response, master_key: bytes, nonce: str = '') -> None:
    if callable(getattr(response, 'render', None)) and not getattr(response, 'is_rendered', True):
        response.render()
    content_type = response.get('Content-Type', '')
    if 'application/json' not in content_type.lower() or not getattr(response, 'content', b''):
        return
    encrypted = encrypt_payload(master_key, response.content, nonce=nonce, http_status=response.status_code)
    response.content = encrypted
    response['Content-Type'] = ENC_MEDIA_TYPE
    response['X-PTI-Enc'] = ENC_VERSION
    response['Content-Length'] = str(len(encrypted))


class DesktopApiMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path_info.startswith('/api/'):
            return self.get_response(request)

        request.get_host()
        if request.path_info == CHALLENGE_PATH:
            response = self.get_response(request)
            add_never_cache_headers(response)
            return response

        has_hmac_headers = any(
            h in request.headers for h in ('X-PTI-Signature', 'X-PTI-Install', 'X-PTI-Nonce', 'X-PTI-Timestamp')
        )
        master_key = None
        req_nonce = ''
        if has_hmac_headers:
            installation, master_key, req_nonce, hmac_error = verify_hmac_headers(
                dict(request.headers),
                request.method,
                request.get_full_path(),
                request.body,
            )
            if installation is None:
                response = JsonResponse(
                    {'detail': hmac_error or 'Firma HMAC inválida.'},
                    status=401,
                    headers={'WWW-Authenticate': 'PTI-HMAC'},
                )
                add_never_cache_headers(response)
                return response
        else:
            auth_header = request.headers.get('Authorization', '')
            if auth_header and not request.is_secure():
                response = JsonResponse(
                    {'detail': 'La autenticación Bearer requiere HTTPS.'},
                    status=401,
                    headers={'WWW-Authenticate': 'Bearer'},
                )
                add_never_cache_headers(response)
                return response
            installation = desktop_installation(auth_header)

        if installation is None:
            response = JsonResponse(
                {'detail': 'Se requiere una credencial de instalación válida.'},
                status=401,
                headers={'WWW-Authenticate': 'Bearer'},
            )
        elif master_key is not None and not _wants_encrypted_response(request):
            response = JsonResponse(
                {'detail': 'En modo HMAC es obligatorio solicitar respuesta cifrada (X-PTI-Accept-Enc: v1).'},
                status=400,
            )
            _encrypt_json_response(response, master_key, req_nonce)
        elif request.method not in {'GET', 'HEAD', 'OPTIONS'} and (
            request.method != 'POST' or request.path_info not in REPORT_PATHS
        ):
            response = JsonResponse(
                {'detail': 'La credencial de instalación tiene acceso de lectura al catálogo.'},
                status=403,
            )
        else:
            is_encrypted_req = (
                request.headers.get('X-PTI-Enc', '').strip().lower() == ENC_VERSION
                or (request.content_type or '').lower() == ENC_MEDIA_TYPE
            )
            if master_key is not None and request.method == 'POST' and request.body and not is_encrypted_req:
                response = JsonResponse(
                    {'detail': 'En modo HMAC el cuerpo POST debe enviarse cifrado.'},
                    status=400,
                )
                _encrypt_json_response(response, master_key, req_nonce)
                add_never_cache_headers(response)
                return response

            if is_encrypted_req:
                if master_key is None:
                    response = JsonResponse(
                        {'detail': 'El cifrado de payload requiere autenticación HMAC.'},
                        status=401,
                    )
                    add_never_cache_headers(response)
                    return response
                try:
                    decrypted = decrypt_payload(master_key, request.body, nonce=req_nonce, http_status=0)
                except ValueError:
                    response = JsonResponse({'detail': 'Payload cifrado inválido.'}, status=400)
                    _encrypt_json_response(response, master_key, req_nonce)
                    add_never_cache_headers(response)
                    return response
                request._body = decrypted
                request.META['CONTENT_TYPE'] = 'application/json'
                request.META['CONTENT_LENGTH'] = str(len(decrypted))

            request.desktop_installation = installation
            request.pti_master_key = master_key
            response = self.get_response(request)

        if master_key is not None and _wants_encrypted_response(request):
            _encrypt_json_response(response, master_key, req_nonce)

        add_never_cache_headers(response)
        return response
