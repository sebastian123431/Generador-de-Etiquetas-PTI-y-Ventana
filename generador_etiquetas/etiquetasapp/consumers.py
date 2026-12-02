import json
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings

from .crypto_transport import encrypt_payload, get_crypto_keys, verify_hmac_headers
from .desktop_auth import desktop_installation

class CatalogoConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.pti_master_key = None
        self.pti_ws_nonce = ''
        self.pti_ws_sequence = 0
        token_hashes = getattr(settings, 'DESKTOP_TOKEN_HASHES', None)
        crypto_keys = get_crypto_keys()
        if token_hashes is not None or crypto_keys or getattr(settings, 'PTI_DESKTOP_FIXED_KEY', ''):
            headers = {
                k.decode('latin-1'): v.decode('latin-1')
                for k, v in self.scope.get('headers', [])
            }
            lower_headers = {k.lower(): v for k, v in headers.items()}
            scheme = self.scope.get('scheme')
            if 'x-pti-signature' in lower_headers:
                path = self.scope.get('path', '/ws/catalogo/notificacion/')
                qs = self.scope.get('query_string', b'').decode('latin-1')
                full_path = f'{path}?{qs}' if qs else path
                install, master_key, nonce, _ = await database_sync_to_async(verify_hmac_headers)(
                    headers, 'GET', full_path, b''
                )
                if install is None:
                    await self.close(code=1008)
                    return
                self.pti_master_key = master_key
                self.pti_ws_nonce = nonce or ''
            else:
                authorization = lower_headers.get('authorization', '')
                if scheme != 'wss' or desktop_installation(authorization) is None:
                    await self.close(code=1008)
                    return
        await self.channel_layer.group_add('catalogo', self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard('catalogo', self.channel_name)

    async def broadcast_message(self, event):
        """Recibe mensajes del group_send y los reenvía al WebSocket.

        Soporta payload en 'text' o en 'message' (compatibilidad).
        En modo HMAC, autentica el nonce de la conexión y el orden del mensaje.
        """
        payload = event.get("text") or event.get("message")

        if payload is None:
            return

        # dict/list -> JSON
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload, ensure_ascii=False)

        # bytes -> str
        if isinstance(payload, (bytes, bytearray)):
            payload = payload.decode("utf-8", errors="ignore")

        text_payload = str(payload)
        if getattr(self, 'pti_master_key', None) is not None:
            self.pti_ws_sequence += 1
            text_payload = encrypt_payload(
                self.pti_master_key,
                text_payload.encode('utf-8'),
                nonce=f'ws:{self.pti_ws_nonce}:{self.pti_ws_sequence}',
            ).decode('utf-8')

        await self.send(text_data=text_payload)
