from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.db.models.functions import Trim
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from etiquetasapp.models import (
    Calibre, CategoriaSAG, GTIN, Packing, Peso, Productor,
    TipoEmbalaje, Trazabilidad, VariedadImprime,
)
from etiquetasapp.trazabilidad_vicuna import filtrar_catalogo_vicuna, ubicaciones_vicuna
from .catalogos import ordenes_publicados
from .orden_catalogos import ordenar_publicados


def embalajes_pti(peso_fijo):
    activos = TipoEmbalaje.objects.filter(activo=True).exclude(dato='')
    modalidad = activos.filter(peso_fijo=peso_fijo)
    return modalidad if modalidad.exists() else activos


def opciones_pti(params):
    peso_fijo = params.get('es_peso_fijo') == '1'
    opciones = {}
    seleccion = {}
    ordenes = ordenes_publicados('productor', 'peso', 'calibre', 'packing', 'cat_sag', 'tipo_embalaje',
                                 'variedad', 'lote', 'variedad_imprime', 'gtin', 'sdp', 'color')

    def agregar(campo, filas, *origen):
        catalogo = 'calibre' if campo == 'calibre_sag' else campo
        orden = ordenar_publicados(filas, ordenes, catalogo, *origen, clave=lambda fila: fila[0])
        opciones[campo] = [{'id': pk, 'texto': texto} for pk, texto in orden]
        anterior = params.get(campo)
        elegido = next((item['id'] for item in opciones[campo] if str(item['id']) == str(anterior)), None)
        if elegido is None and orden:
            elegido = orden[0][0]
        seleccion[campo] = elegido
        return elegido

    vicuna = ubicaciones_vicuna()
    agregar('productor', Productor.objects.filter(
        activo=True, ubicacion_id__in=vicuna,
    ).order_by('dato', 'pk').values_list('id', 'dato'))
    agregar('peso', Peso.objects.filter(activo=True).order_by('dato', 'pk').values_list('id', 'dato'))
    agregar('calibre_sag', Calibre.objects.filter(activo=True, solo_ventana_uva=False)
            .order_by('dato', 'pk').values_list('id', 'dato'))

    agregar('packing', (
        (pk, f'{sector} {dato}'.strip())
        for pk, sector, dato in Packing.objects.filter(activo=True)
        .filter(Q(ubicacion_id__in=vicuna) | Q(ubicacion_id=None)).order_by('dato', 'pk')
        .values_list('id', 'codigo_sector', 'dato')
    ))
    agregar('cat_sag', CategoriaSAG.objects.values_list('id', 'nombre'))
    agregar('tipo_embalaje', embalajes_pti(peso_fijo).order_by('dato', 'pk').values_list('id', 'dato'))

    traza = filtrar_catalogo_vicuna(Trazabilidad.objects.filter(productor_id=seleccion['productor']), vicuna)
    variedad = agregar('variedad', traza.filter(variedad__activo=True)
                       .order_by('variedad__dato', 'variedad_id').values_list('variedad_id', 'variedad__dato').distinct(),
                       seleccion['productor'])
    if variedad is not None:
        traza = traza.filter(variedad_id=variedad)
    lote = agregar('lote', traza.filter(lote__activo=True)
                   .order_by('lote__dato', 'lote_id').values_list('lote_id', 'lote__dato').distinct(),
                   seleccion['productor'], variedad)
    if lote is not None:
        traza = traza.filter(lote_id=lote)

    gtins = GTIN.objects.filter(activo=True, peso_fijo=peso_fijo).order_by('gtin', 'pk')
    impresiones = VariedadImprime.objects.filter(
        activo=True, id__in=traza.values('variedad_imprime_id'), gtins__gtin__in=gtins
    )
    if variedad is not None:
        impresiones = impresiones.filter(variedadvariedadimprime_variedad__variedad_id=variedad)
    impresion = agregar('variedad_imprime', (
        (pk, f'{codigo} {dato}'.strip())
        for pk, codigo, dato in impresiones.order_by('var_interno', 'dato', 'pk')
        .values_list('id', 'var_interno', 'dato').distinct()
    ), 'pti', variedad)
    gtins_permitidos = gtins.filter(variedades_imprime__variedad_imprime_id=impresion) if impresion else gtins.none()
    agregar('gtin', gtins_permitidos.values_list('id', 'gtin'), impresion, int(peso_fijo))

    traza = traza.filter(variedad_imprime_id=impresion, sdp__activo=True).alias(codigo_sdp=Trim('sdp__dato')).exclude(codigo_sdp='')
    sdp = agregar('sdp', traza.order_by('sdp__dato', 'sdp_id').values_list('sdp_id', 'sdp__dato').distinct(),
                  seleccion['productor'], variedad, lote)
    colores = traza.filter(sdp_id=sdp, color__activo=True).order_by('color__nombre', 'color_id').values_list(
        'color_id', 'color__nombre', 'color__descripcion'
    ).distinct()
    agregar('color', [(pk, f'{nombre} — {detalle}' if detalle else nombre) for pk, nombre, detalle in colores])
    return {'opciones': opciones, 'seleccion': seleccion}


@login_required
@require_GET
def pti_preview_options(request):
    return JsonResponse(opciones_pti(request.GET))
