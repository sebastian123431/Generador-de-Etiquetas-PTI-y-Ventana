import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from django.test import Client, TestCase

from generador_etiquetas.security_shield import reset_shield_for_tests


class SecurityShieldTests(TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.history_file = Path(self._tmpdir.name) / 'seguridad_ips.txt'
        reset_shield_for_tests(self.history_file)

    def tearDown(self):
        reset_shield_for_tests()
        self._tmpdir.cleanup()

    def test_sondeo_ruta_bot_bloquea_ip_y_no_afecta_otras(self):
        bot = Client()
        resp = bot.get('/mcp', REMOTE_ADDR='45.156.128.56')
        self.assertEqual(resp.status_code, 404)

        bloqueado = bot.get('/vistas/login/', REMOTE_ADDR='45.156.128.56')
        self.assertEqual(bloqueado.status_code, 429)

        normal = Client().get('/vistas/login/', REMOTE_ADDR='192.168.3.50')
        self.assertEqual(normal.status_code, 200)

        contenido = self.history_file.read_text(encoding='utf-8')
        self.assertIn('IP=45.156.128.56', contenido)
        self.assertIn('FALTAS=1', contenido)
        self.assertIn('BLOQUEO=15m', contenido)

    def test_sondeo_api_scanner_401_bloquea_al_instante(self):
        bot = Client()
        resp = bot.get('/api/users/', REMOTE_ADDR='205.210.31.163')
        self.assertIn(resp.status_code, (401, 404))

        bloqueado = bot.get('/vistas/login/', REMOTE_ADDR='205.210.31.163')
        self.assertEqual(bloqueado.status_code, 429)

    def test_metodo_http_invalido_bloquea_ip(self):
        c = Client()
        resp = c.generic('TMND', '/', REMOTE_ADDR='35.210.198.246')
        self.assertEqual(resp.status_code, 405)

        siguiente = c.get('/vistas/login/', REMOTE_ADDR='35.210.198.246')
        self.assertEqual(siguiente.status_code, 429)

    def test_rafaga_404_bloquea_al_quinto_intento(self):
        c = Client()
        for i in range(5):
            r = c.get(f'/ruta-que-no-existe-{i}/', REMOTE_ADDR='203.0.113.10')
            self.assertEqual(r.status_code, 404)

        bloqueado = c.get('/vistas/login/', REMOTE_ADDR='203.0.113.10')
        self.assertEqual(bloqueado.status_code, 429)

    def test_fuerza_bruta_login_bloquea_al_quinto_fallo(self):
        c = Client()
        for _ in range(5):
            r = c.post(
                '/vistas/login/',
                {'username': 'admin', 'password': 'incorrecta'},
                REMOTE_ADDR='203.0.113.20',
            )
            self.assertEqual(r.status_code, 200)

        bloqueado = c.get('/vistas/login/', REMOTE_ADDR='203.0.113.20')
        self.assertEqual(bloqueado.status_code, 429)

    def test_reincidencia_y_persistencia_desde_txt(self):
        # 1. Bloqueo activo persiste tras reiniciar memoria
        Client().get('/mcp', REMOTE_ADDR='198.51.100.77')
        reset_shield_for_tests(self.history_file)
        tras_reinicio = Client().get('/vistas/login/', REMOTE_ADDR='198.51.100.77')
        self.assertEqual(tras_reinicio.status_code, 429)

        # 2. Si el bloqueo previo ya expiró, la siguiente falta sube a FALTAS=2 y BLOQUEO=2h
        expirado = (datetime.now() - timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S')
        self.history_file.write_text(
            f'2026-12-02 08:00:00 | IP=198.51.100.88 | FALTAS=1 | BLOQUEO=15m | HASTA={expirado} | MOTIVO=sondeo_ruta:/mcp\n',
            encoding='utf-8',
        )
        reset_shield_for_tests(self.history_file)
        Client().get('/sse', REMOTE_ADDR='198.51.100.88')
        contenido = self.history_file.read_text(encoding='utf-8')
        self.assertIn('IP=198.51.100.88 | FALTAS=2 | BLOQUEO=2h', contenido)
