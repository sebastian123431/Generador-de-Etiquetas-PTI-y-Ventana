import os
from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from django.conf import settings
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "generador_etiquetas.settings")
django_asgi_app = get_asgi_application()

from etiquetasapp.routing import websocket_urlpatterns


async def reject_websocket(scope, receive, send):
    await receive()
    await send({"type": "websocket.close", "code": 1008})


application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": (
        AuthMiddlewareStack(URLRouter(websocket_urlpatterns))
        if settings.ENABLE_DESKTOP_SYNC else reject_websocket
    ),
})
