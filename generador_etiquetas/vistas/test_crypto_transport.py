import json
import time
from uuid import UUID

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.test import TestCase, TransactionTestCase, override_settings

from etiquetasapp.crypto_transport import (
    ENC_MEDIA_TYPE,
    compute_request_signature,
    decrypt_payload,
    derive_installation_key,
    derive_keys,
    encrypt_payload,
    reset_replay_cache_for_tests,
)
from etiquetasapp.models import ConsumedNonce, InstalacionPTI, MensajeActualizacion, VersionCatalogoPTI
from generador_etiquetas.asgi import application

INSTALACION = UUID('20000000-0000-4000-8000-000000000001')
MASTER_KEY_HEX = '0123456789abcdef' * 4
MASTER_KEY = bytes.fromhex(MASTER_KEY_HEX)


@override_settings(
    DESKTOP_TOKEN_HASHES=None,
    PTI_DESKTOP_CRYPTO_KEYS={str(INSTALACION): MASTER_KEY_HEX},
    MIDDLEWARE=[*settings.MIDDLEWARE, 'etiquetasapp.desktop_auth.DesktopApiMiddleware'],
)
class CryptoTransportTests(TestCase):
    def setUp(self):
        reset_replay_cache_for_tests()

    def _firmar_headers(self, method: str, path_with_query: str, body: bytes = b'', accept_enc: bool = True,
                        *, key: bytes = MASTER_KEY) -> dict:
        challenge = self.client.get('/api/auth/challenge/')
        self.assertEqual(challenge.status_code, 200)
        nonce = challenge.json()['nonce']
        ts = int(time.time())
        k_auth, _, _ = derive_keys(key)
        sig = compute_request_signature(k_auth, nonce, ts, method, path_with_query, body)
        headers = {
            'X-PTI-Install': str(INSTALACION),
            'X-PTI-Nonce': nonce,
            'X-PTI-Timestamp': str(ts),
            'X-PTI-Signature': sig,
        }
        if accept_enc:
            headers['X-PTI-Accept-Enc'] = 'v1'
        return headers

    def test_get_cifrado_vinculado_a_nonce_y_status_y_replay_persistente(self):
        # Con DESKTOP_TOKEN_HASHES=None, un Bearer inválido debe devolver 401 y no 500
        resp_bearer = self.client.get('/api/productor/', headers={'Authorization': f'Bearer {INSTALACION}.{"a" * 64}'})
        self.assertEqual(resp_bearer.status_code, 401)

        headers = self._firmar_headers('GET', '/api/productor/')
        nonce = headers['X-PTI-Nonce']
        resp = self.client.get('/api/productor/', headers=headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['X-PTI-Enc'], 'v1')
        self.assertIn(ENC_MEDIA_TYPE, resp['Content-Type'])

        # Descifrar con nonce y status exactos funciona; alterar nonce o status falla por AAD/HMAC
        descifrado = json.loads(decrypt_payload(MASTER_KEY, resp.content, nonce=nonce, http_status=200).decode('utf-8'))
        self.assertIsInstance(descifrado, list)
        with self.assertRaises(ValueError):
            decrypt_payload(MASTER_KEY, resp.content, nonce='otro-nonce', http_status=200)
        with self.assertRaises(ValueError):
            decrypt_payload(MASTER_KEY, resp.content, nonce=nonce, http_status=400)

        # Replay persistente en BD debe ser rechazado con 401
        self.assertEqual(ConsumedNonce.objects.count(), 1)
        replay = self.client.get('/api/productor/', headers=headers)
        self.assertEqual(replay.status_code, 401)

    def test_hmac_exige_cifrado_en_solicitud_y_respuesta(self):
        # Sin X-PTI-Accept-Enc: v1 debe devolver 400 cifrado
        headers_sin_enc = self._firmar_headers('GET', '/api/productor/', accept_enc=False)
        resp_sin = self.client.get('/api/productor/', headers=headers_sin_enc)
        self.assertEqual(resp_sin.status_code, 400)

        # POST en claro bajo HMAC debe devolver 400 cifrado
        path = '/api/pti/estado-instalacion/'
        plain_body = json.dumps({'instalacion': str(INSTALACION), 'equipo': 'PC', 'revision_aplicada': None}).encode()
        headers_post = self._firmar_headers('POST', path, plain_body)
        resp_plain = self.client.post(path, data=plain_body, content_type='application/json', headers=headers_post)
        self.assertEqual(resp_plain.status_code, 400)
        err = json.loads(decrypt_payload(MASTER_KEY, resp_plain.content, nonce=headers_post['X-PTI-Nonce'], http_status=400))
        self.assertIn('cifrado', err['detail'].lower())

    def test_alta_y_limpieza_de_nonces_conservan_revision_y_avisos(self):
        VersionCatalogoPTI.objects.update_or_create(pk=1, defaults={
            'revision': 101, 'revision_pti': 99, 'revision_ventana_uva': 98, 'revision_ventana_citrico': 97,
        })
        avisos = list(MensajeActualizacion.objects.values_list('pk', flat=True))
        vencido = ConsumedNonce.objects.create(nonce_hash='f' * 64, expires_at=0)

        path = '/api/productor/'
        respuesta = self.client.get(path, headers=self._firmar_headers('GET', path))

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(ConsumedNonce.objects.filter(pk=vencido.pk).exists())
        self.assertEqual(ConsumedNonce.objects.count(), 1)
        version = VersionCatalogoPTI.objects.get(pk=1)
        self.assertEqual((version.revision, version.revision_pti, version.revision_ventana_uva,
                          version.revision_ventana_citrico), (101, 99, 98, 97))
        self.assertEqual(list(MensajeActualizacion.objects.values_list('pk', flat=True)), avisos)

    @override_settings(PTI_DESKTOP_CRYPTO_KEYS={}, PTI_DESKTOP_FIXED_KEY=MASTER_KEY_HEX)
    def test_clave_fija_autentica_sin_alta_y_vincula_el_uuid(self):
        path = '/api/productor/'
        key_incorrecta = derive_installation_key(b'\xff' * 32, str(INSTALACION))
        self.assertEqual(self.client.get(path, headers=self._firmar_headers('GET', path, key=key_incorrecta)).status_code,
                         401)
        key = derive_installation_key(MASTER_KEY, str(INSTALACION))
        headers = self._firmar_headers('GET', path, key=key)
        otro_equipo = {**headers, 'X-PTI-Install': '20000000-0000-4000-8000-000000000002'}
        self.assertEqual(self.client.get(path, headers=otro_equipo).status_code, 401)
        respuesta = self.client.get(path, headers=headers)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIsInstance(json.loads(decrypt_payload(key, respuesta.content,
                                                        nonce=headers['X-PTI-Nonce'], http_status=200)), list)
        self.assertEqual(self.client.get(path, headers=headers).status_code, 401)

    def test_post_cifrado_y_respuesta_cifrada_incluyendo_gzip(self):
        challenge = self.client.get('/api/auth/challenge/')
        nonce = challenge.json()['nonce']
        ts = int(time.time())
        payload = {
            'instalacion': str(INSTALACION),
            'equipo': 'PC-CRIPTO-01',
            'revision_aplicada': None,
            'comentario_relleno': 'x' * 700,
        }
        raw_body = json.dumps(payload).encode('utf-8')
        enc_body = encrypt_payload(MASTER_KEY, raw_body, nonce=nonce, http_status=0)
        self.assertEqual(json.loads(enc_body.decode('utf-8'))['comp'], 'gzip')

        path = '/api/pti/estado-instalacion/'
        k_auth, _, _ = derive_keys(MASTER_KEY)
        sig = compute_request_signature(k_auth, nonce, ts, 'POST', path, enc_body)
        headers = {
            'X-PTI-Install': str(INSTALACION),
            'X-PTI-Nonce': nonce,
            'X-PTI-Timestamp': str(ts),
            'X-PTI-Signature': sig,
            'X-PTI-Enc': 'v1',
            'X-PTI-Accept-Enc': 'v1',
        }
        resp = self.client.post(path, data=enc_body, content_type=ENC_MEDIA_TYPE, headers=headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['X-PTI-Enc'], 'v1')
        resp_json = json.loads(decrypt_payload(MASTER_KEY, resp.content, nonce=nonce, http_status=200).decode('utf-8'))
        self.assertIn('revisiones', resp_json)
        self.assertTrue(InstalacionPTI.objects.filter(pk=INSTALACION).exists())

    def test_tag_hmac_alterado_es_rechazado_antes_de_descifrar(self):
        path = '/api/pti/estado-instalacion/'
        challenge = self.client.get('/api/auth/challenge/')
        nonce = challenge.json()['nonce']
        ts = int(time.time())
        enc_body = json.loads(encrypt_payload(MASTER_KEY, b'{"instalacion":"bad"}', nonce=nonce, http_status=0).decode('utf-8'))
        enc_body['tag'] = 'A' * 43 + '='
        tampered = json.dumps(enc_body).encode('utf-8')
        k_auth, _, _ = derive_keys(MASTER_KEY)
        sig = compute_request_signature(k_auth, nonce, ts, 'POST', path, tampered)
        headers = {
            'X-PTI-Install': str(INSTALACION),
            'X-PTI-Nonce': nonce,
            'X-PTI-Timestamp': str(ts),
            'X-PTI-Signature': sig,
            'X-PTI-Enc': 'v1',
            'X-PTI-Accept-Enc': 'v1',
        }
        resp = self.client.post(path, data=tampered, content_type=ENC_MEDIA_TYPE, headers=headers)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp['X-PTI-Enc'], 'v1')
        err_json = json.loads(decrypt_payload(MASTER_KEY, resp.content, nonce=nonce, http_status=400).decode('utf-8'))
        self.assertIn('detail', err_json)


@override_settings(
    DESKTOP_TOKEN_HASHES=None,
    PTI_DESKTOP_CRYPTO_KEYS={str(INSTALACION): MASTER_KEY_HEX},
)
class CryptoWebSocketTests(TransactionTestCase):
    def test_websocket_acepta_ws_con_hmac_y_cifra_mensajes(self):
        reset_replay_cache_for_tests()
        challenge = self.client.get('/api/auth/challenge/')
        nonce = challenge.json()['nonce']
        ts = int(time.time())
        k_auth, _, _ = derive_keys(MASTER_KEY)
        sig = compute_request_signature(k_auth, nonce, ts, 'GET', '/ws/catalogo/notificacion/', b'')
        ws_headers = [
            (b'x-pti-install', str(INSTALACION).encode('latin-1')),
            (b'x-pti-nonce', nonce.encode('latin-1')),
            (b'x-pti-timestamp', str(ts).encode('latin-1')),
            (b'x-pti-signature', sig.encode('latin-1')),
        ]

        async def _probar():
            comm_no_auth = WebsocketCommunicator(application, 'ws://localhost/ws/catalogo/notificacion/')
            connected, _ = await comm_no_auth.connect()
            self.assertFalse(connected)

            comm_hmac = WebsocketCommunicator(
                application,
                'ws://localhost/ws/catalogo/notificacion/',
                headers=ws_headers,
            )
            connected, _ = await comm_hmac.connect()
            self.assertTrue(connected)

            channel_layer = get_channel_layer()
            await channel_layer.group_send('catalogo', {'type': 'broadcast_message', 'text': {'tipo': 'catalogo_actualizado', 'catalogo': 'gtin'}})
            primer_mensaje = (await comm_hmac.receive_from()).encode('utf-8')
            decrypted = json.loads(decrypt_payload(MASTER_KEY, primer_mensaje, nonce=f'ws:{nonce}:1'))
            self.assertEqual(decrypted['tipo'], 'catalogo_actualizado')
            await channel_layer.group_send('catalogo', {'type': 'broadcast_message', 'text': {'tipo': 'mensajes_actualizados'}})
            segundo_mensaje = (await comm_hmac.receive_from()).encode('utf-8')
            decrypted = json.loads(decrypt_payload(MASTER_KEY, segundo_mensaje, nonce=f'ws:{nonce}:2'))
            self.assertEqual(decrypted['tipo'], 'mensajes_actualizados')
            with self.assertRaises(ValueError):
                decrypt_payload(MASTER_KEY, primer_mensaje, nonce=f'ws:{nonce}:2')
            await comm_hmac.disconnect()

        async_to_sync(_probar)()
