from rest_framework import status, views, viewsets
from rest_framework.response import Response
from rest_framework.decorators import action
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator

from .models import (
    Peso,
    CategoriaSAG,
    Color,
    Productor,
    Variedad,
    Lote,
    Ubicacion,
    Packing,
    TipoEmbalaje,
    Calibre,
    GTIN,
    SDP,
    VariedadImprime,
    VariedadImprime_GTIN,
    Trazabilidad,
    VariedadVariedadImprime_variedad,
    Recibidor,
    Cantidad_Cajas,
    variedad_citrico,
    packing_citrico,
    calibre_citrico,
    tipo_embalaje_citrico,
    recibidor_citrico,
    productor_citrico,
    cantidad_cajas_citrico,
)
from .serializers import (
    PesoSerializer, CategoriaSAGSerializer, ColorSerializer, ProductorSerializer, VariedadSerializer,
    LoteSerializer, UbicacionSerializer, PackingSerializer, TipoEmbalajeSerializer, CalibreSerializer,
    GTINSerializer, SDPSerializer, VariedadImprimeGTINSerializer, RecibidorSerializer,
    VariedadCitricoSerializer, PackingCitricoSerializer, CalibreCitricoSerializer, TipoEmbalajeCitricoSerializer,
    RecibidorCitricoSerializer, ProductorCitricoSerializer, CantidadCajasCitricoSerializer
)
from .trazabilidad_vicuna import filtrar_catalogo_vicuna


class CatalogoVicunaViewSet(viewsets.ModelViewSet):
    def get_queryset(self):
        consulta = super().get_queryset()
        return filtrar_catalogo_vicuna(consulta) if self.action == 'list' else consulta


# ViewSets individuales para cada modelo
class VariedadImprime_GTINViewSet(viewsets.ModelViewSet):
    queryset = VariedadImprime_GTIN.objects.all().order_by('variedad_imprime', 'gtin')
    serializer_class = VariedadImprimeGTINSerializer

class PesoViewSet(viewsets.ModelViewSet):
    queryset = Peso.objects.all().order_by('dato')
    serializer_class = PesoSerializer

class CategoriaSAGViewSet(viewsets.ModelViewSet):
    queryset = CategoriaSAG.objects.all().order_by('orden', 'nombre')
    serializer_class = CategoriaSAGSerializer

class ColorViewSet(viewsets.ModelViewSet):
    queryset = Color.objects.all().order_by('nombre')
    serializer_class = ColorSerializer

class ProductorViewSet(CatalogoVicunaViewSet):
    queryset = Productor.objects.all().order_by('dato')
    serializer_class = ProductorSerializer

class VariedadViewSet(viewsets.ModelViewSet):
    queryset = Variedad.objects.all().order_by('dato')
    serializer_class = VariedadSerializer

class LoteViewSet(viewsets.ModelViewSet):
    queryset = Lote.objects.all().order_by('dato')
    serializer_class = LoteSerializer

class UbicacionViewSet(viewsets.ModelViewSet):
    queryset = Ubicacion.objects.order_by('region', 'provincia', 'comuna')
    serializer_class = UbicacionSerializer

    def get_queryset(self):
        return filtrar_catalogo_vicuna(super().get_queryset())

class PackingViewSet(CatalogoVicunaViewSet):
    queryset = Packing.objects.all().select_related('ubicacion').order_by('dato')
    serializer_class = PackingSerializer

class TipoEmbalajeViewSet(viewsets.ModelViewSet):
    queryset = TipoEmbalaje.objects.all().order_by('dato')
    serializer_class = TipoEmbalajeSerializer

class CalibreViewSet(viewsets.ModelViewSet):
    queryset = Calibre.objects.all().order_by('dato')
    serializer_class = CalibreSerializer

class GTINViewSet(viewsets.ModelViewSet):
    queryset = GTIN.objects.all().order_by('gtin')
    serializer_class = GTINSerializer

class SDPViewSet(CatalogoVicunaViewSet):
    queryset = SDP.objects.all().order_by('dato')
    serializer_class = SDPSerializer

class VariedadImprimeViewSet(viewsets.ModelViewSet):
    queryset = VariedadImprime.objects.all().order_by('dato')
    from .serializers import VariedadImprimeSerializer
    serializer_class = VariedadImprimeSerializer

class VariedadVariedadImprimeVariedadViewSet(viewsets.ModelViewSet):
    queryset = VariedadVariedadImprime_variedad.objects.all()
    from .serializers import VariedadVariedadImprimeVariedadSerializer
    serializer_class = VariedadVariedadImprimeVariedadSerializer

class TrazabilidadViewSet(CatalogoVicunaViewSet):
    queryset = Trazabilidad.objects.all()
    from .serializers import TrazabilidadSerializer
    serializer_class = TrazabilidadSerializer

class RecibidorViewSet(viewsets.ModelViewSet):
    queryset = Recibidor.objects.all().order_by('dato')
    from .serializers import RecibidorSerializer
    serializer_class = RecibidorSerializer


class CantidadCajasViewSet(viewsets.ModelViewSet):
    queryset = Cantidad_Cajas.objects.all().order_by('cantidad')
    from .serializers import CantidadCajasSerializer
    serializer_class = CantidadCajasSerializer


class VariedadCitricoViewSet(viewsets.ModelViewSet):
    queryset = variedad_citrico.objects.all().order_by('variedad')
    serializer_class = VariedadCitricoSerializer


class PackingCitricoViewSet(viewsets.ModelViewSet):
    queryset = packing_citrico.objects.all().order_by('packing')
    serializer_class = PackingCitricoSerializer


class CalibreCitricoViewSet(viewsets.ModelViewSet):
    queryset = calibre_citrico.objects.all()
    serializer_class = CalibreCitricoSerializer


class TipoEmbalajeCitricoViewSet(viewsets.ModelViewSet):
    queryset = tipo_embalaje_citrico.objects.all().order_by('tipo_embalaje')
    serializer_class = TipoEmbalajeCitricoSerializer


class RecibidorCitricoViewSet(viewsets.ModelViewSet):
    queryset = recibidor_citrico.objects.all().order_by('recibidor')
    serializer_class = RecibidorCitricoSerializer


class ProductorCitricoViewSet(viewsets.ModelViewSet):
    queryset = productor_citrico.objects.all().order_by('dato')
    serializer_class = ProductorCitricoSerializer


class CantidadCajasCitricoViewSet(viewsets.ModelViewSet):
    queryset = cantidad_cajas_citrico.objects.all().order_by('cantidad_cajas')
    serializer_class = CantidadCajasCitricoSerializer

