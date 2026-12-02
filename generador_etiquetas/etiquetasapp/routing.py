from django.urls import re_path
from . import consumers

from django.urls import re_path
from .consumers import CatalogoConsumer

websocket_urlpatterns = [
    re_path(r"ws/catalogo/notificacion/?$", CatalogoConsumer.as_asgi()),
]