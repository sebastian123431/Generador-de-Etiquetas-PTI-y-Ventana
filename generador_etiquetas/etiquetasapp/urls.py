from django.urls import path


from django.urls import path, include

from rest_framework.routers import DefaultRouter
from .codigos_bolsa import catalogo_codigos_bolsa
from vistas.views import orden_catalogos_sync
from etiquetasapp.actualizaciones import contexto_catalogo, estado_instalacion_pti, historial_catalogo, marcar_mensaje_leido
from etiquetasapp.crypto_transport import auth_challenge
from etiquetasapp.views import (
    PesoViewSet, CategoriaSAGViewSet, ColorViewSet,
    ProductorViewSet, VariedadViewSet, LoteViewSet, UbicacionViewSet, PackingViewSet,
    TipoEmbalajeViewSet, CalibreViewSet, GTINViewSet, SDPViewSet, VariedadImprime_GTINViewSet,
    VariedadImprimeViewSet, VariedadVariedadImprimeVariedadViewSet, TrazabilidadViewSet, RecibidorViewSet,
    CantidadCajasViewSet, VariedadCitricoViewSet, PackingCitricoViewSet, CalibreCitricoViewSet, TipoEmbalajeCitricoViewSet,
    RecibidorCitricoViewSet, ProductorCitricoViewSet, CantidadCajasCitricoViewSet
)

router = DefaultRouter()
router.register(r'peso', PesoViewSet)
router.register(r'categoria-sag', CategoriaSAGViewSet)
router.register(r'color', ColorViewSet)
router.register(r'productor', ProductorViewSet)
router.register(r'variedad', VariedadViewSet)
router.register(r'lote', LoteViewSet)
router.register(r'ubicacion', UbicacionViewSet)
router.register(r'packing', PackingViewSet)
router.register(r'tipo-embalaje', TipoEmbalajeViewSet)
router.register(r'calibre', CalibreViewSet)
router.register(r'gtin', GTINViewSet)
router.register(r'sdp', SDPViewSet)

router.register(r'variedad-imprime', VariedadImprimeViewSet)
router.register(r'variedad-variedadimprime', VariedadVariedadImprimeVariedadViewSet)
router.register(r'trazabilidad', TrazabilidadViewSet)
router.register(r'variedad-imprime-gtin', VariedadImprime_GTINViewSet)
router.register(r'recibidor',RecibidorViewSet)
router.register(r'cantidad-cajas', CantidadCajasViewSet)
router.register(r'variedad-citrico', VariedadCitricoViewSet)
router.register(r'packing-citrico', PackingCitricoViewSet)
router.register(r'calibre-citrico', CalibreCitricoViewSet)
router.register(r'tipo-embalaje-citrico', TipoEmbalajeCitricoViewSet)
router.register(r'recibidor-citrico', RecibidorCitricoViewSet)
router.register(r'productor-citrico', ProductorCitricoViewSet)
router.register(r'cantidad-cajas-citrico', CantidadCajasCitricoViewSet)

urlpatterns = [
    path('auth/challenge/', auth_challenge, name='auth_challenge'),
    path('orden-catalogos/', orden_catalogos_sync, name='orden_catalogos_sync'),
    path('reglas-bolsa/', catalogo_codigos_bolsa, name='catalogo_codigos_bolsa'),
    path('catalogo/contexto/', contexto_catalogo, name='contexto_catalogo'),
    path('pti/estado-instalacion/', estado_instalacion_pti, name='estado_instalacion_pti'),
    path('catalogo/historial/', historial_catalogo, name='historial_catalogo'),
    path('catalogo/marcar-leido/', marcar_mensaje_leido, name='marcar_mensaje_leido'),
    path('', include(router.urls)),
]
