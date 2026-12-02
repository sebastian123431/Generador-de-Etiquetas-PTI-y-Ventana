import logging
import sqlite3
import sys
import threading
import time
from contextlib import closing
from datetime import date
from pathlib import Path

from django.conf import settings

logger = logging.getLogger('generador_etiquetas.backup')

_STARTED = False
_LOCK = threading.Lock()
_CHECK_INTERVAL_SECONDS = 3600  # Revisa cada hora si cambió el día
_RETENTION_DAYS = 30


def _backup_dir() -> Path:
    base_dir = Path(getattr(settings, 'BASE_DIR', Path(__file__).resolve().parent.parent))
    return base_dir / 'respaldos_diarios'


def _db_path() -> Path | None:
    db_cfg = getattr(settings, 'DATABASES', {}).get('default', {})
    if db_cfg.get('ENGINE') != 'django.db.backends.sqlite3':
        return None
    name = db_cfg.get('NAME')
    if not name or str(name) == ':memory:':
        return None
    path = Path(name)
    return path if path.is_file() else None


def realizar_respaldo_diario(
    source_db: Path | None = None,
    backup_dir: Path | None = None,
    hoy: date | None = None,
    retention_days: int = _RETENTION_DAYS,
) -> Path | None:
    """Genera un respaldo consistente de SQLite para la fecha indicada si aún no existe."""
    src = source_db or _db_path()
    if src is None or not src.is_file():
        return None

    target_dir = backup_dir or _backup_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    fecha = hoy or date.today()
    destino = target_dir / f'db_{fecha.isoformat()}.sqlite3'
    if destino.exists():
        return destino

    temporal = target_dir / f'.tmp_db_{fecha.isoformat()}.sqlite3'
    try:
        with closing(sqlite3.connect(str(src), timeout=20.0)) as src_conn:
            with closing(sqlite3.connect(str(temporal))) as dst_conn:
                src_conn.backup(dst_conn)
        temporal.replace(destino)
        logger.info('[RESPALDO] Respaldo diario creado: %s', destino.name)
    except Exception as exc:
        logger.error('[RESPALDO] Error al crear respaldo diario: %s', exc)
        try:
            if temporal.exists():
                temporal.unlink()
        except OSError:
            pass
        return None

    if retention_days > 0:
        archivos = sorted(target_dir.glob('db_*.sqlite3'))
        excedente = len(archivos) - retention_days
        for viejo in archivos[:max(0, excedente)]:
            try:
                viejo.unlink()
            except OSError:
                pass

    return destino


def _loop_respaldo_diario() -> None:
    while True:
        try:
            realizar_respaldo_diario()
        except Exception as exc:
            logger.error('[RESPALDO] Error en ciclo diario: %s', exc)
        time.sleep(_CHECK_INTERVAL_SECONDS)


def iniciar_respaldo_automatico() -> None:
    """Inicia el hilo de respaldo diario solo cuando se ejecuta el servidor web."""
    global _STARTED
    if 'test' in sys.argv:
        return
    if not any(cmd in sys.argv for cmd in ('runserver', 'uvicorn', 'daphne')):
        return
    with _LOCK:
        if _STARTED:
            return
        _STARTED = True
        t = threading.Thread(target=_loop_respaldo_diario, name='pti-daily-backup', daemon=True)
        t.start()
