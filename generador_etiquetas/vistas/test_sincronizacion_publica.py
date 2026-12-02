from hashlib import sha256
from uuid import UUID

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from etiquetasapp.models import InstalacionPTI


INSTALACION = UUID('10000000-0000-4000-8000-000000000001')
OTRA_INSTALACION = UUID('10000000-0000-4000-8000-000000000002')
SECRETO = 'a1' * 32
AUTORIZACION = {'Authorization': f'Bearer {INSTALACION}.{SECRETO}'}


@override_settings(
    DESKTOP_TOKEN_HASHES={str(INSTALACION): sha256(SECRETO.encode()).hexdigest()},
    MIDDLEWARE=[*settings.MIDDLEWARE, 'etiquetasapp.desktop_auth.DesktopApiMiddleware'],
)
class SincronizacionPublicaTests(TestCase):
    def test_catalogo_exige_credencial_de_equipo_aunque_haya_sesion_web(self):
        self.client.force_login(get_user_model().objects.create_user('operador-web'))
        url = '/api/productor/'
        # Bearer sobre HTTP plano debe ser rechazado con 401
        self.assertEqual(self.client.get(url, headers=AUTORIZACION).status_code, 401)

        respuesta = self.client.get(url, secure=True)
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(respuesta['WWW-Authenticate'], 'Bearer')

        respuesta = self.client.get(url, headers=AUTORIZACION, secure=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertEqual(self.client.post(url, {}, headers=AUTORIZACION, secure=True).status_code, 403)

    def test_reporte_y_bandeja_solo_pertenecen_a_la_instalacion_autorizada(self):
        estado = '/api/pti/estado-instalacion/'
        datos = {'equipo': 'PC de pruebas', 'revision_aplicada': None}
        for instalacion, esperado in ((OTRA_INSTALACION, 403), (INSTALACION, 200)):
            respuesta = self.client.post(
                estado, {**datos, 'instalacion': str(instalacion)}, content_type='application/json',
                headers=AUTORIZACION, secure=True,
            )
            self.assertEqual(respuesta.status_code, esperado)

        self.assertTrue(InstalacionPTI.objects.filter(pk=INSTALACION).exists())
        self.assertFalse(InstalacionPTI.objects.filter(pk=OTRA_INSTALACION).exists())
        historial = '/api/catalogo/historial/'
        self.assertEqual(self.client.get(historial, headers=AUTORIZACION, secure=True).status_code, 200)
        self.assertEqual(self.client.get(historial, {'instalacion': str(OTRA_INSTALACION)},
                                         headers=AUTORIZACION, secure=True).status_code, 403)
        lectura = self.client.post(
            '/api/catalogo/marcar-leido/', {'instalacion': str(OTRA_INSTALACION), 'mensaje': 1},
            content_type='application/json', headers=AUTORIZACION, secure=True,
        )
        self.assertEqual(lectura.status_code, 403)
