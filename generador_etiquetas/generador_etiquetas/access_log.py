import logging
import time
from uuid import UUID

logger = logging.getLogger('generador_etiquetas.access')

_STATIC_PREFIXES = ('/static/', '/favicon.ico')
_INSTALL_NAME_CACHE = {}


def _client_ip(request) -> str:
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '').strip()
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '-')


def _winforms_equipo(install_id: str) -> str:
    cached = _INSTALL_NAME_CACHE.get(install_id)
    if cached:
        return cached
    try:
        uid = UUID(install_id)
    except ValueError:
        return ''
    try:
        from etiquetasapp.models import InstalacionPTI

        equipo = (
            InstalacionPTI.objects.filter(id=uid)
            .values_list('equipo', flat=True)
            .first()
        )
        if equipo:
            _INSTALL_NAME_CACHE[install_id] = equipo
            return equipo
    except Exception:
        pass
    return ''


def _actor_label(request, path: str) -> str:
    user = getattr(request, 'user', None)
    if user is not None and getattr(user, 'is_authenticated', False):
        return f'web:{user.get_username()}'

    install_id = request.headers.get('X-PTI-Install', '').strip()
    if install_id:
        equipo = _winforms_equipo(install_id)
        if equipo:
            return f'winforms:{equipo} ({install_id[:8]})'
        return f'winforms:{install_id[:8]}'

    if request.method == 'POST' and 'login' in path:
        intento = (request.POST.get('username') or '').strip()
        if intento:
            return f'web:login-fallido({intento})'

    return 'anonimo'


class AccessLogMiddleware:
    """Registra en consola cada acceso web o petición API con usuario/equipo y ruta."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.monotonic()
        response = self.get_response(request)
        path = request.path_info or request.path
        if not path.startswith(_STATIC_PREFIXES):
            elapsed_ms = int((time.monotonic() - start) * 1000)
            logger.info(
                '%s [%s] %s %s -> %s (%dms)',
                _client_ip(request),
                _actor_label(request, path),
                request.method,
                path,
                response.status_code,
                elapsed_ms,
            )
        return response
