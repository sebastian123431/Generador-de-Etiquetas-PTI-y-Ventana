import logging
import re
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.http import HttpResponse

logger = logging.getLogger('generador_etiquetas.security')

_ALLOWED_METHODS = frozenset({'GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'})
_LOCAL_IPS = frozenset({'127.0.0.1', '::1'})

# Rutas típicas de escáneres automáticos que nunca existen en este sistema.
_SCANNER_EXACT_OR_PREFIX = (
    '/mcp',
    '/sse',
    '/pub/',
    '/files/',
    '/phpinfo.php',
    '/api-auth/',
    '/schema/',
    '/api/mcp',
    '/api/users',
    '/api/v1/',
    '/api/v2/',
    '/.env',
    '/.git',
    '/wp-login',
    '/wp-admin',
    '/wp-content',
    '/phpmyadmin',
    '/pma',
    '/cgi-bin',
    '/xmlrpc.php',
    '/actuator',
    '/boaform',
    '/shell',
    '/console',
)

STRIKE_DURATIONS = (
    15 * 60,        # 1ª falta: 15 minutos
    2 * 60 * 60,    # 2ª falta: 2 horas
    24 * 60 * 60,   # 3ª falta o más: 24 horas
)
SCAN_WINDOW_SECONDS = 60             # Ventana para contar 401/403/404
SCAN_MAX_HITS = 5                    # 5 errores en 60s -> bloqueo
LOGIN_WINDOW_SECONDS = 5 * 60        # Ventana para intentos fallidos de login
LOGIN_MAX_FAILS = 5                  # 5 logins fallidos en 5m -> bloqueo

_LINE_RE = re.compile(
    r'^.+?\|\s*IP=([^\s|]+)\s*\|\s*FALTAS=(\d+)\s*\|\s*BLOQUEO=[^|]+\|\s*HASTA=(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*\|\s*MOTIVO=(.+)$'
)

_LOCK = threading.Lock()
_BLOCKED_IPS: dict[str, tuple[float, str]] = {}
_STRIKES: dict[str, int] = {}
_SCAN_HITS: dict[str, deque[float]] = {}
_LOGIN_FAILS: dict[str, deque[float]] = {}
_LOADED = False
_CUSTOM_HISTORY_FILE: Path | None = None


def _history_file_path() -> Path:
    if _CUSTOM_HISTORY_FILE is not None:
        return _CUSTOM_HISTORY_FILE
    base_dir = getattr(settings, 'BASE_DIR', None)
    if base_dir:
        return Path(base_dir) / 'seguridad_ips.txt'
    return Path(__file__).resolve().parent.parent / 'seguridad_ips.txt'


def reset_shield_for_tests(history_file: Path | None = None) -> None:
    global _LOADED, _CUSTOM_HISTORY_FILE
    with _LOCK:
        _BLOCKED_IPS.clear()
        _STRIKES.clear()
        _SCAN_HITS.clear()
        _LOGIN_FAILS.clear()
        _CUSTOM_HISTORY_FILE = history_file
        _LOADED = False


def _ensure_loaded(now: float) -> None:
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    path = _history_file_path()
    if not path.is_file():
        return
    try:
        with path.open('r', encoding='utf-8') as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith('#'):
                    continue
                m = _LINE_RE.match(line)
                if not m:
                    continue
                ip, strikes_str, until_str, reason = m.groups()
                strikes = int(strikes_str)
                if strikes > _STRIKES.get(ip, 0):
                    _STRIKES[ip] = strikes
                try:
                    until_ts = datetime.strptime(until_str, '%Y-%m-%d %H:%M:%S').timestamp()
                except ValueError:
                    continue
                if until_ts > now:
                    _BLOCKED_IPS[ip] = (until_ts, reason.strip())
    except OSError as exc:
        logger.warning('[SEGURIDAD] No se pudo leer %s: %s', path, exc)


def _format_duration(seconds: int) -> str:
    if seconds >= 3600:
        return f'{seconds // 3600}h'
    return f'{max(1, seconds // 60)}m'


def _append_history(ip: str, strikes: int, duration: int, now: float, until: float, reason: str) -> None:
    path = _history_file_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not path.exists() or path.stat().st_size == 0
        now_txt = datetime.fromtimestamp(now).strftime('%Y-%m-%d %H:%M:%S')
        until_txt = datetime.fromtimestamp(until).strftime('%Y-%m-%d %H:%M:%S')
        dur_txt = _format_duration(duration)
        safe_reason = reason.replace('\r', ' ').replace('\n', ' ').strip()
        with path.open('a', encoding='utf-8') as fh:
            if is_new:
                fh.write('# Historial de IPs bloqueadas por SecurityShieldMiddleware\n')
            fh.write(
                f'{now_txt} | IP={ip} | FALTAS={strikes} | BLOQUEO={dur_txt} '
                f'| HASTA={until_txt} | MOTIVO={safe_reason}\n'
            )
    except OSError as exc:
        logger.warning('[SEGURIDAD] No se pudo escribir en %s: %s', path, exc)


def _client_ip(request) -> str:
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '').strip()
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '') or ''


def _is_scanner_path(path: str) -> bool:
    low = path.lower()
    return any(low == prefix or low.startswith(prefix) for prefix in _SCANNER_EXACT_OR_PREFIX)


def _prune(bucket: deque[float], cutoff: float) -> None:
    while bucket and bucket[0] < cutoff:
        bucket.popleft()


def _block_ip(ip: str, now: float, reason: str) -> None:
    strikes = _STRIKES.get(ip, 0) + 1
    _STRIKES[ip] = strikes
    duration = STRIKE_DURATIONS[min(strikes - 1, len(STRIKE_DURATIONS) - 1)]
    until = now + duration
    _BLOCKED_IPS[ip] = (until, reason)
    _SCAN_HITS.pop(ip, None)
    _LOGIN_FAILS.pop(ip, None)
    _append_history(ip, strikes, duration, now, until, reason)
    logger.warning(
        '[SEGURIDAD] IP %s BLOQUEADA %s (falta #%d, motivo: %s)',
        ip,
        _format_duration(duration),
        strikes,
        reason,
    )


class SecurityShieldMiddleware:
    """Detecta sondeos de rutas, métodos HTTP inválidos y fuerza bruta, con bloqueo progresivo e historial TXT."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ip = _client_ip(request)
        now = time.time()

        if ip and ip not in _LOCAL_IPS:
            with _LOCK:
                _ensure_loaded(now)
                blocked = _BLOCKED_IPS.get(ip)
                if blocked is not None:
                    until, _ = blocked
                    if now < until:
                        return HttpResponse(
                            'Acceso bloqueado temporalmente por actividad sospechosa.',
                            status=429,
                            content_type='text/plain; charset=utf-8',
                        )
                    _BLOCKED_IPS.pop(ip, None)

        if request.method not in _ALLOWED_METHODS:
            if ip and ip not in _LOCAL_IPS:
                with _LOCK:
                    _ensure_loaded(now)
                    _block_ip(ip, now, f'metodo_invalido:{request.method}')
            return HttpResponse(
                'Método HTTP no permitido.',
                status=405,
                content_type='text/plain; charset=utf-8',
            )

        response = self.get_response(request)

        if not ip or ip in _LOCAL_IPS:
            return response

        user = getattr(request, 'user', None)
        if user is not None and getattr(user, 'is_authenticated', False):
            return response

        path = request.path_info or request.path
        status = response.status_code

        # WinForms autenticado correctamente con HMAC no debe penalizarse
        if path.startswith('/api/') and status < 400:
            return response

        with _LOCK:
            _ensure_loaded(now)
            if status in (401, 403, 404) and _is_scanner_path(path):
                _block_ip(ip, now, f'sondeo_ruta:{path}')
                return response

            if request.method == 'POST' and 'login' in path.lower() and status == 200:
                fails = _LOGIN_FAILS.setdefault(ip, deque())
                _prune(fails, now - LOGIN_WINDOW_SECONDS)
                fails.append(now)
                if len(fails) >= LOGIN_MAX_FAILS:
                    _block_ip(ip, now, 'fuerza_bruta_login')
                return response

            if status in (401, 403, 404):
                hits = _SCAN_HITS.setdefault(ip, deque())
                _prune(hits, now - SCAN_WINDOW_SECONDS)
                hits.append(now)
                if len(hits) >= SCAN_MAX_HITS:
                    _block_ip(ip, now, f'sondeo_multiple:{status}:{path}')

        return response
