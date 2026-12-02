import re

from django.core.exceptions import ValidationError

from etiquetasapp.models import Packing, Productor, SDP, Ubicacion
from etiquetasapp.trazabilidad_vicuna import ubicaciones_vicuna


CAMPOS_UBICACION = (
    ('region', 'Región'), ('provincia', 'Provincia'), ('comuna', 'Comuna'),
    ('ggn', 'GGN'), ('gln', 'GLN'),
)


def ubicaciones_para(modelo):
    ubicaciones = Ubicacion.objects.filter(activo=True)
    ubicaciones = ubicaciones.filter(pk__in=ubicaciones_vicuna())
    return ubicaciones.order_by('region', 'provincia', 'comuna', 'pk')


def campo_ubicacion(modelo):
    return {
        'tipo': 'ubicacion', 'name': 'ubicacion_id', 'label': 'Ubicación',
        'opciones': [
            {'id': u.pk, 'text': f'{u.region}, {u.provincia}, {u.comuna} · GGN {u.ggn} · GLN {u.gln}'}
            for u in ubicaciones_para(modelo)
        ],
        'campos_nuevos': [
            {'name': clave, 'label': etiqueta, 'max_length': Ubicacion._meta.get_field(clave).max_length}
            for clave, etiqueta in CAMPOS_UBICACION
        ] if modelo is Packing else [],
    }


def asignar_ubicacion(modelo, datos, valores, actual=None):
    if modelo not in (Packing, Productor, SDP):
        return
    disponibles = ubicaciones_para(modelo)
    if 'ubicacion_id' not in datos:
        if actual is None and modelo in (Productor, SDP):
            candidatos = list(disponibles.values_list('pk', flat=True)[:2])
            if len(candidatos) > 1:
                raise ValidationError('Selecciona la ubicación de Vicuña.')
            if candidatos:
                valores['ubicacion_id'] = candidatos[0]
        return
    valor = datos['ubicacion_id']
    if valor == 'nueva' and modelo is Packing:
        nueva = datos.get('nueva_ubicacion')
        if not isinstance(nueva, dict):
            raise ValidationError('Completa la ubicación del packing.')
        campos = {}
        for clave, etiqueta in CAMPOS_UBICACION:
            entrada = nueva.get(clave)
            if not isinstance(entrada, str) or not entrada.strip():
                raise ValidationError(f'Completa el campo {etiqueta} de la ubicación.')
            campo = Ubicacion._meta.get_field(clave)
            campos[clave] = campo.clean(entrada.strip(), None)
            if clave in ('ggn', 'gln') and not re.fullmatch(r'[0-9]+', campos[clave]):
                raise ValidationError(f'Escribe el {etiqueta} en dígitos, incluidos los ceros iniciales.')
        ubicacion = disponibles.filter(**campos).first() or Ubicacion.objects.create(**campos)
        valores['ubicacion_id'] = ubicacion.pk
    elif valor in (None, '') and modelo is Packing:
        valores['ubicacion_id'] = None
    elif re.fullmatch(r'[0-9]{1,19}', str(valor)) and 1 <= int(valor) <= 2**63 - 1:
        destino = int(valor)
        if actual and actual.ubicacion_id == destino or disponibles.filter(pk=destino).exists():
            valores['ubicacion_id'] = destino
        else:
            raise ValidationError('La ubicación elegida ya no está disponible en ese catálogo.')
    else:
        raise ValidationError('Selecciona una ubicación del catálogo.')
