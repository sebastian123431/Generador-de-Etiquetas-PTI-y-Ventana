from collections import defaultdict

from django.db import migrations
from django.db.models import F
from django.utils import timezone

from etiquetasapp.models import NombreVariedadField


def trasladar_enlaces(consulta, origen, destino, campos):
    existentes = set(consulta.filter(variedad_id=destino).values_list(*campos))
    for pk, *datos in consulta.filter(variedad_id=origen).values_list('pk', *campos):
        enlace = consulta.filter(pk=pk)
        clave = tuple(datos)
        if clave in existentes:
            enlace.delete()
        else:
            enlace.update(variedad_id=destino)
            existentes.add(clave)


def normalizar_variedades(apps, schema_editor):
    alias = schema_editor.connection.alias
    variedades = apps.get_model('etiquetasapp', 'Variedad').objects.using(alias)
    trazabilidad = apps.get_model('etiquetasapp', 'Trazabilidad').objects.using(alias)
    impresiones = apps.get_model('etiquetasapp', 'VariedadVariedadImprime_variedad').objects.using(alias)
    etiquetas = [apps.get_model('vistas', modelo).objects.using(alias) for modelo in (
        'EtiquetaPTI', 'EtiquetaVentana', 'EtiquetaVentanaUva',
    )]

    nombres = defaultdict(list)
    for variedad in variedades.all():
        nombres[variedad.dato.strip().upper()].append(variedad)

    sustituciones = {}
    cambios = False
    for nombre, grupo in nombres.items():
        principal = min(grupo, key=lambda fila: (not fila.activo, fila.dato != nombre, fila.pk))
        for variedad in grupo:
            if variedad.pk == principal.pk:
                continue
            trasladar_enlaces(trazabilidad, variedad.pk, principal.pk, (
                'productor_id', 'lote_id', 'sdp_id', 'color_id', 'variedad_imprime_id',
            ))
            trasladar_enlaces(impresiones, variedad.pk, principal.pk, ('variedad_imprime_id',))
            for registros in etiquetas:
                registros.filter(variedad_id=variedad.pk).update(variedad_id=principal.pk)
            variedades.filter(pk=variedad.pk).delete()
            sustituciones[variedad.pk] = principal.pk
            cambios = True
        if principal.dato != nombre:
            variedades.filter(pk=principal.pk).update(dato=nombre)
            cambios = True

    if sustituciones:
        ordenes = apps.get_model('vistas', 'OrdenCatalogo').objects.using(alias)
        orden = ordenes.filter(pk='variedad').first()
        if orden:
            ids_previos = set(orden.ids)
            ids = (sustituciones.get(pk, pk) for pk in orden.ids if sustituciones.get(pk) not in ids_previos)
            ordenes.filter(pk=orden.pk).update(ids=list(dict.fromkeys(ids)))

    if cambios:
        versiones = apps.get_model('etiquetasapp', 'VersionCatalogoPTI').objects.using(alias)
        versiones.get_or_create(pk=1)
        versiones.filter(pk=1).update(
            revision=F('revision') + 1, revision_pti=F('revision_pti') + 1,
            revision_ventana_uva=F('revision_ventana_uva') + 1, modificado_en=timezone.now(),
        )
        mensajes = apps.get_model('etiquetasapp', 'MensajeActualizacion').objects.using(alias)
        mensajes.create(
            modulo='pti_y_ventana_uva', revision=versiones.get(pk=1).revision,
            detalle='Se escribieron en mayúsculas los nombres del catálogo de variedades de uva.',
        )


class Migration(migrations.Migration):
    dependencies = [
        ('etiquetasapp', '0029_nomenclatura_vicuna'),
        ('vistas', '0003_ortografia_catalogos'),
    ]
    operations = [
        migrations.RunPython(normalizar_variedades, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='variedad', name='dato', field=NombreVariedadField(max_length=80, unique=True),
        ),
    ]
