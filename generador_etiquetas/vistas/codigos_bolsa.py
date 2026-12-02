import json

from django import forms
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from etiquetasapp.codigos_bolsa import codigo_bolsa_valido
from etiquetasapp.models import GTIN, ReglaCodigoBolsa, TipoEmbalaje
from .seleccion_pti import embalajes_pti


def tipos_embalaje_bolsa(gtin):
    return embalajes_pti(gtin.peso_fijo).exclude(
        Q(omitir_codigo_bolsa=True) | Q(dato__iexact='GRANEL') | Q(dato__iexact='BWR'),
    )


class ReglaBolsaForm(forms.ModelForm):
    class Meta:
        model = ReglaCodigoBolsa
        fields = ('tipo_embalaje', 'enlace_variedad', 'codigo', 'activo')

    def __init__(self, data, *, gtin, instance):
        super().__init__(data, instance=instance)
        self.embalajes = tipos_embalaje_bolsa(gtin)
        self.fields['tipo_embalaje'].queryset = TipoEmbalaje.objects.filter(
            Q(pk__in=self.embalajes) | Q(pk=instance.tipo_embalaje_id),
        )
        self.fields['tipo_embalaje'].error_messages['invalid_choice'] = (
            'Elige un embalaje activo de la modalidad de peso de este GTIN.'
        )
        self.fields['enlace_variedad'].queryset = gtin.variedades_imprime.filter(
            Q(variedad_imprime__activo=True) | Q(pk=instance.enlace_variedad_id),
        )

    def clean(self):
        datos = super().clean()
        embalaje = datos.get('tipo_embalaje')
        enlace = datos.get('enlace_variedad')
        if datos.get('activo'):
            if embalaje and not self.embalajes.filter(pk=embalaje.pk).exists():
                self.add_error('tipo_embalaje', 'Elige un embalaje activo de la modalidad de peso de este GTIN.')
            if enlace and not enlace.variedad_imprime.activo:
                self.add_error('enlace_variedad', 'Elige una variedad impresa activa.')
        return datos


def filas_reglas(reglas):
    return [
        {
            'id': regla.pk, 'gtin_id': regla.gtin_id,
            'embalaje': regla.tipo_embalaje.dato, 'tipo_embalaje': regla.tipo_embalaje_id,
            'variedad': str(regla.enlace_variedad.variedad_imprime) if regla.enlace_variedad_id else '',
            'enlace_variedad': regla.enlace_variedad_id, 'codigo': regla.codigo, 'activo': regla.activo,
        }
        for regla in reglas.select_related('tipo_embalaje', 'enlace_variedad__variedad_imprime')
        .order_by('gtin__gtin', 'gtin__peso_fijo', 'gtin_id', 'tipo_embalaje__dato', 'enlace_variedad_id', '-activo', 'pk')
    ]


@login_required
@never_cache
@require_GET
def pti_lista_codigos_bolsa(request):
    reglas = filas_reglas(ReglaCodigoBolsa.objects.all())
    gtins = GTIN.objects.filter(Q(activo=True) | Q(pk__in=ReglaCodigoBolsa.objects.values('gtin_id')))
    return JsonResponse({
        'gtins': [
            {
                'id': gtin.pk, 'gtin': str(gtin), 'peso_fijo': gtin.peso_fijo, 'activo': gtin.activo,
                'codigo_general': gtin.cod_bolsa.strip() if codigo_bolsa_valido(gtin.cod_bolsa.strip()) else '',
            }
            for gtin in gtins.order_by('gtin', 'peso_fijo', 'plu', 'pk')
        ],
        'reglas': reglas,
    })


def estado_reglas(gtin):
    return {
        'gtin': str(gtin),
        'peso_fijo': gtin.peso_fijo,
        'codigo_general': gtin.cod_bolsa.strip(),
        'embalajes': list(tipos_embalaje_bolsa(gtin).order_by('dato', 'pk').values('id', 'dato')),
        'variedades': [
            {'id': enlace.pk, 'dato': str(enlace.variedad_imprime)}
            for enlace in gtin.variedades_imprime.filter(variedad_imprime__activo=True)
            .select_related('variedad_imprime').order_by('variedad_imprime__var_interno', 'variedad_imprime__dato')
        ],
        'reglas': filas_reglas(gtin.reglas_bolsa.all()),
    }


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def pti_codigos_bolsa(request, gtin_id):
    gtin = get_object_or_404(GTIN, pk=gtin_id)
    if request.method == 'GET':
        return JsonResponse(estado_reglas(gtin))

    try:
        datos = json.loads(request.body)
        if (not isinstance(datos, dict) or not isinstance(datos.get('activo'), bool)
                or not isinstance(datos.get('codigo'), str)):
            raise ValueError
        regla_id = datos.get('id')
        if regla_id is not None and (type(regla_id) is not int or not 1 <= regla_id <= 2**63 - 1):
            raise ValueError
    except (TypeError, ValueError):
        return JsonResponse({'error': 'Revisa los datos del código de bolsa.'}, status=400)
    if regla_id is None:
        regla = ReglaCodigoBolsa(gtin=gtin)
    else:
        regla = gtin.reglas_bolsa.filter(pk=regla_id).first()
        if regla is None:
            return JsonResponse({'error': 'El código de bolsa ya no está disponible para este GTIN.'}, status=404)
    formulario = ReglaBolsaForm(datos, gtin=gtin, instance=regla)
    if not formulario.is_valid():
        mensaje = next(iter(formulario.errors.values()))[0]
        return JsonResponse({'error': mensaje}, status=400)
    try:
        with transaction.atomic():
            formulario.save()
    except IntegrityError:
        return JsonResponse({'error': 'Ya hay un código de bolsa activo para ese embalaje y variedad. Edita el código existente o desactívalo.'}, status=409)
    return JsonResponse(estado_reglas(gtin))
