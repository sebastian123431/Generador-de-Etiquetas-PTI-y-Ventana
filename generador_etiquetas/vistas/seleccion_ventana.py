from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.db.models.functions import Trim
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from etiquetasapp.models import (
    Calibre, Cantidad_Cajas, Packing, Productor, Recibidor,
    SDP, TipoEmbalaje, Trazabilidad, VariedadImprime,
    calibre_citrico, cantidad_cajas_citrico, packing_citrico,
    productor_citrico, recibidor_citrico, tipo_embalaje_citrico, variedad_citrico,
)
from etiquetasapp.trazabilidad_vicuna import filtrar_catalogo_vicuna, ubicaciones_vicuna
from .catalogos import ordenes_publicados
from .orden_catalogos import ordenar_publicados


CATALOGOS_VENTANA_CITRICO = (
    ('recibidor', 'Recibidor', recibidor_citrico, 'recibidor'),
    ('packing', 'Packing', packing_citrico, 'packing'),
    ('productor', 'Productor', productor_citrico, 'dato'),
    ('variedad', 'Variedad', variedad_citrico, 'variedad'),
    ('tipo_embalaje', 'Tipo de Embalaje', tipo_embalaje_citrico, 'tipo_embalaje'),
    ('calibre_sag', 'Calibre SAG', calibre_citrico, 'dato'),
    ('cantidad_cajas', 'Cantidad de Cajas', cantidad_cajas_citrico, 'cantidad_cajas'),
)


def origenes_ventana_uva(vicuna):
    return filtrar_catalogo_vicuna(Trazabilidad.objects.filter(
        productor__activo=True,
        variedad__activo=True, lote__activo=True,
    ), vicuna)


def impresiones_ventana_uva(origen):
    return VariedadImprime.objects.filter(activo=True, id__in=origen.values('variedad_imprime_id')).order_by(
        'var_interno', 'dato', 'pk',
    )


def sdps_ventana_uva(origen, vicuna):
    return SDP.objects.filter(
        activo=True, ubicacion_id__in=vicuna, id__in=origen.values('sdp_id'),
    ).alias(codigo=Trim('dato')).exclude(codigo='').order_by('dato', 'pk')


def opciones_ventana_uva(params):
    opciones = {}
    seleccion = {}
    vicuna = ubicaciones_vicuna()
    ordenes = ordenes_publicados('recibidor', 'packing', 'productor', 'tipo_embalaje', 'calibre',
                                 'cantidad_cajas', 'variedad', 'lote', 'variedad_imprime', 'sdp')
    peso_fijo = params.get('es_peso_fijo') == '1'

    def agregar(campo, filas, *origen):
        catalogo = 'calibre' if campo == 'calibre_sag' else campo
        filas = ordenar_publicados(filas, ordenes, catalogo, *origen, clave=lambda fila: fila[0])
        opciones[campo] = [{'id': pk, 'texto': str(texto)} for pk, texto in filas]
        anterior = params.get(campo)
        elegido = next((item['id'] for item in opciones[campo] if str(item['id']) == str(anterior)), None)
        if elegido is None and filas:
            elegido = filas[0][0]
        seleccion[campo] = elegido
        return elegido

    agregar('recibidor', Recibidor.objects.filter(activo=True).order_by('dato', 'pk').values_list('id', 'dato'))
    agregar('packing', Packing.objects.filter(activo=True).filter(Q(ubicacion_id__in=vicuna) | Q(ubicacion_id=None))
            .order_by('dato', 'pk').values_list('id', 'dato'))
    agregar('productor', Productor.objects.filter(activo=True, ubicacion_id__in=vicuna).order_by('dato', 'pk').values_list('id', 'dato'))
    agregar('tipo_embalaje', TipoEmbalaje.objects.filter(activo=True, peso_fijo=peso_fijo).exclude(dato='')
            .order_by('dato', 'pk').values_list('id', 'dato'), 'uva')
    agregar('calibre_sag', Calibre.objects.filter(activo=True).order_by('dato', 'pk').values_list('id', 'dato'))
    agregar('cantidad_cajas', Cantidad_Cajas.objects.filter(activo=True).order_by('cantidad', 'pk').values_list('id', 'cantidad'))

    origen = origenes_ventana_uva(vicuna).filter(productor_id=seleccion['productor'])
    variedad = agregar('variedad', origen.order_by('variedad__dato', 'variedad_id')
                       .values_list('variedad_id', 'variedad__dato').distinct(), seleccion['productor'])
    origen = origen.filter(variedad_id=variedad)
    lote = agregar('lote', origen.order_by('lote__dato', 'lote_id').values_list('lote_id', 'lote__dato').distinct(),
                   seleccion['productor'], variedad)
    origen = origen.filter(lote_id=lote)
    agregar('variedad_imprime', (
        (pk, f'{codigo} {dato}'.strip())
        for pk, codigo, dato in impresiones_ventana_uva(origen).values_list('id', 'var_interno', 'dato')
    ), 'uva', variedad)
    agregar('sdp', sdps_ventana_uva(origen, vicuna).values_list('id', 'dato'), seleccion['productor'], variedad, lote)

    seleccion['fecha_agricola'] = params.get('fecha_agricola', '0101')
    seleccion['linea'] = params.get('linea', '01')
    return {'opciones': opciones, 'seleccion': seleccion}


def opciones_ventana_citrico(params):
    opciones = {}
    seleccion = {}
    ordenes = ordenes_publicados(*(modelo._meta.model_name for _, _, modelo, _ in CATALOGOS_VENTANA_CITRICO))

    for campo, _, modelo, texto in CATALOGOS_VENTANA_CITRICO:
        filas = ordenar_publicados(modelo.objects.filter(activo=True).order_by(texto, 'pk').values_list('id', texto),
                                    ordenes, modelo._meta.model_name, clave=lambda fila: fila[0])
        opciones[campo] = [{'id': pk, 'texto': str(texto)} for pk, texto in filas]
        anterior = params.get(campo)
        elegido = next((item['id'] for item in opciones[campo] if str(item['id']) == str(anterior)), None)
        if elegido is None and filas:
            elegido = filas[0][0]
        seleccion[campo] = elegido

    seleccion['lote_txt'] = params.get('lote_txt', '1001')
    seleccion['fecha_agricola'] = params.get('fecha_agricola', '0101')
    seleccion['linea'] = params.get('linea', '01')
    return {'opciones': opciones, 'seleccion': seleccion}


@login_required
@require_GET
def ventana_uva_preview_options(request):
    return JsonResponse(opciones_ventana_uva(request.GET))


@login_required
@require_GET
def ventana_citrico_preview_options(request):
    return JsonResponse(opciones_ventana_citrico(request.GET))
