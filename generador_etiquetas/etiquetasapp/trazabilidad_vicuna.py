from django.db.models import Q
from django.db.models.functions import Trim

from .models import Packing, SDP, Trazabilidad, Ubicacion


COMUNAS_ORIGEN_HABILITADAS = ('vicuña', 'vicuna', 'diaguitas')


def ubicaciones_vicuna():
    return [
        pk for pk, comuna in Ubicacion.objects.values_list('pk', 'comuna')
        if (comuna or '').strip().casefold() in COMUNAS_ORIGEN_HABILITADAS
    ]


ubicaciones_vicuna_y_diaguitas = ubicaciones_vicuna


def filtrar_catalogo_vicuna(consulta, ubicaciones=None):
    if ubicaciones is None:
        ubicaciones = ubicaciones_vicuna()
    if consulta.model is Trazabilidad:
        return consulta.filter(productor__ubicacion_id__in=ubicaciones).alias(codigo_sdp=Trim('sdp__dato')).filter(
            Q(sdp__ubicacion_id__in=ubicaciones) | Q(codigo_sdp='', sdp__ubicacion_id__isnull=True)
        )
    if consulta.model is SDP:
        enlaces = Trazabilidad.objects.filter(productor__ubicacion_id__in=ubicaciones).values('sdp_id')
        return consulta.alias(codigo_sdp=Trim('dato')).filter(
            Q(ubicacion_id__in=ubicaciones) | Q(codigo_sdp='', id__in=enlaces, ubicacion_id__isnull=True)
        )
    if consulta.model is Packing:
        return consulta.filter(
            Q(ubicacion_id__in=ubicaciones) | Q(ubicacion_id__isnull=True)
        )
    if consulta.model is Ubicacion:
        return consulta.filter(pk__in=ubicaciones)
    return consulta.filter(ubicacion_id__in=ubicaciones)
