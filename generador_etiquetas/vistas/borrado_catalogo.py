import hashlib
import json
from collections import defaultdict

from django.db import OperationalError, transaction
from django.db.models.deletion import Collector
from django.http import JsonResponse

from etiquetasapp.models import GTIN, ReglaCodigoBolsa


def impacto_borrado(registro):
    colector = Collector(using=registro._state.db)
    colector.collect([registro])
    relaciones = defaultdict(set)
    for modelo, filas in colector.data.items():
        relaciones[modelo].update(fila.pk for fila in filas if fila != registro)
    for consulta in colector.fast_deletes:
        relaciones[consulta.model].update(consulta.values_list('pk', flat=True))

    identificadores = [
        (modelo._meta.label_lower, sorted(filas))
        for modelo, filas in relaciones.items() if filas
    ]
    nombre = str(registro)
    if isinstance(registro, GTIN):
        nombre += ' · Peso fijo' if registro.peso_fijo else ' · Peso variable'
    identidad = [registro._meta.label_lower, registro.pk, nombre, sorted(identificadores)]
    confirmacion = hashlib.sha256(json.dumps(identidad).encode()).hexdigest()
    grupos = []
    for modelo, filas in relaciones.items():
        cantidad = len(filas)
        if cantidad:
            singular = modelo._meta.verbose_name
            plural = modelo._meta.verbose_name_plural
            if modelo is ReglaCodigoBolsa:
                singular, plural = 'código de bolsa por embalaje', 'códigos de bolsa por embalaje'
            grupos.append({'nombre': str(singular if cantidad == 1 else plural), 'cantidad': cantidad})
    return {
        'nombre': nombre,
        'confirmacion': confirmacion,
        'relaciones': grupos,
    }


def responder_borrado(modelo, pk, consultar, confirmacion=None, *, exigir_confirmacion=True):
    try:
        with transaction.atomic():
            registro = modelo.objects.select_for_update().filter(pk=pk).first()
            if registro is None:
                return JsonResponse({'ok': False, 'message': 'El registro ya no está disponible.'}, status=404)
            impacto = impacto_borrado(registro)
            if consultar:
                return JsonResponse(impacto, headers={'Cache-Control': 'no-store'})
            if (exigir_confirmacion or impacto['relaciones']) and impacto['confirmacion'] != confirmacion:
                return JsonResponse({
                    'ok': False, 'message': 'Revisa la confirmación de eliminación. Los enlaces pueden haber cambiado.',
                }, status=409)
            registro.delete()
    except OperationalError:
        return JsonResponse({'ok': False, 'message': 'El catálogo está ocupado. Vuelve a intentar el borrado.'}, status=409)
    return JsonResponse({'ok': True})
