import sqlite3
import tempfile
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from django.test import TestCase

from generador_etiquetas.db_backup import realizar_respaldo_diario


class DbBackupTests(TestCase):
    def test_crea_respaldo_integro_y_respeta_retencion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'db.sqlite3'
            backup_dir = root / 'respaldos_diarios'

            with closing(sqlite3.connect(str(src))) as conn:
                conn.execute('CREATE TABLE prueba (id INTEGER PRIMARY KEY, nombre TEXT)')
                conn.execute("INSERT INTO prueba (nombre) VALUES ('ok')")
                conn.commit()

            hoy = date(2026, 12, 2)
            for offset in range(1, 5):
                dia_ant = hoy - timedelta(days=offset)
                realizar_respaldo_diario(src, backup_dir, hoy=dia_ant, retention_days=30)

            respaldo = realizar_respaldo_diario(src, backup_dir, hoy=hoy, retention_days=3)
            self.assertIsNotNone(respaldo)
            self.assertTrue(respaldo.is_file())

            with closing(sqlite3.connect(str(respaldo))) as check_conn:
                integrity = check_conn.execute('PRAGMA integrity_check;').fetchone()[0]
                row = check_conn.execute('SELECT nombre FROM prueba').fetchone()
            self.assertEqual(integrity, 'ok')
            self.assertEqual(row, ('ok',))

            archivos = sorted(backup_dir.glob('db_*.sqlite3'))
            self.assertEqual(len(archivos), 3)
            self.assertEqual([a.name for a in archivos], [
                'db_2026-11-30.sqlite3',
                'db_2026-12-01.sqlite3',
                'db_2026-12-02.sqlite3',
            ])
