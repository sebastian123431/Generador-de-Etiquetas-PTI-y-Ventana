from django.apps import AppConfig
from django.db.backends.signals import connection_created


def _configure_sqlite(sender, connection, **kwargs):
    if connection.vendor == 'sqlite':
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA journal_mode=WAL;')
            cursor.execute('PRAGMA synchronous=NORMAL;')
            cursor.execute('PRAGMA busy_timeout=20000;')


class VoiceappConfig(AppConfig):
    name = 'etiquetasapp'
    verbose_name = 'Voice Application'

    def ready(self):
        connection_created.connect(_configure_sqlite, dispatch_uid='etiquetasapp_sqlite_wal')
        try:
            from generador_etiquetas.db_backup import iniciar_respaldo_automatico
            iniciar_respaldo_automatico()
        except Exception:
            pass
        # Importar signals para que se registren
        try:
            import etiquetasapp.signals  # noqa: F401
        except Exception:
            # Evitar romper la carga de la app si hay errores en signals
            pass
