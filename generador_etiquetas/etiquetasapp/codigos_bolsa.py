import re

from django.db.models import F, Q
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import ReglaCodigoBolsa


def codigo_bolsa_valido(codigo):
    return bool(re.fullmatch(r'[0-9]*[1-9][0-9]*', codigo or ''))


def reglas_bolsa_aplicables():
    return ReglaCodigoBolsa.objects.filter(activo=True, tipo_embalaje__activo=True).filter(
        Q(enlace_variedad=None) | Q(enlace_variedad__gtin_id=F('gtin_id'), enlace_variedad__variedad_imprime__activo=True),
    )


def resolver_codigo_bolsa(gtin, embalaje, variante):
    if embalaje and (getattr(embalaje, 'omitir_codigo_bolsa', False) or embalaje.dato.strip().casefold() in ('granel', 'bwr')):
        origen = 'granel' if embalaje.dato.strip().casefold() == 'granel' else 'sin_codigo_bolsa'
        return '', origen
    if gtin and embalaje:
        regla = reglas_bolsa_aplicables().filter(gtin=gtin, tipo_embalaje=embalaje).filter(
            Q(enlace_variedad=None) | Q(enlace_variedad__variedad_imprime=variante),
        ).order_by(F('enlace_variedad_id').desc(nulls_last=True)).first()
        if regla:
            return regla.codigo, 'variedad' if regla.enlace_variedad_id else 'embalaje'
    codigo = (gtin.cod_bolsa or '').strip() if gtin else ''
    return (codigo, 'gtin') if codigo_bolsa_valido(codigo) else ('', 'faltante')


@never_cache
@require_GET
def catalogo_codigos_bolsa(request):
    filas = reglas_bolsa_aplicables().order_by('pk').values(
        'id', 'gtin_id', 'tipo_embalaje_id', 'enlace_variedad_id', 'codigo',
    )
    return JsonResponse(list(filas), safe=False)
