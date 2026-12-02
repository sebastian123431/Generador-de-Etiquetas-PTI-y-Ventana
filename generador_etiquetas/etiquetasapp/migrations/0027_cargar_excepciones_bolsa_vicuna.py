from django.db import migrations
from django.db.models import F
from django.utils import timezone


VARIEDADES_ROJAS = (
    ('15', 'Sheegene 20 - Allison™'),
    ('17', 'Sheegene 13 - Timco™'),
    ('21', 'Sheegene 12 - Krissy™'),
    ('27', 'Arratwentynine - Arra29'),
    ('32', 'IFG Three - Sweet Celebration™'),
    ('35', 'IFG Nineteen - Candy Hearts™'),
)

# Coincidencias de Voice Pick Code con los enlaces del catálogo PTI de Vicuña.
EXCEPCIONES = (
    ('17808771833441', 'BZUHB', '041220517435', VARIEDADES_ROJAS),
    ('17808771840562', 'BZUNF', '0019260000781', (
        ('31', 'IFG Sixteen - Sweet Favors™'),
        ('91', 'Maylen® (Iniagrape-one cv.)'),
    )),
    ('17808771844980', 'BZUNF', '0019260000774', (
        ('11', 'Arrafifteen - Arra15'),
        ('23', 'Sheegene 2 - Timpson™'),
        ('30', 'Sheegene 17 - Great Green™'),
        ('36', 'IFG Ten - Sweet Globe™'),
        ('38', 'Sugrathirtyfive - Autumn Crisp®'),
    )),
    ('17808771846359', 'BZUNF', '0019260000767', VARIEDADES_ROJAS),
)


def cargar_excepciones(apps, schema_editor):
    alias = schema_editor.connection.alias
    gtins = apps.get_model('etiquetasapp', 'GTIN').objects.using(alias)
    embalajes = apps.get_model('etiquetasapp', 'TipoEmbalaje').objects.using(alias)
    enlaces = apps.get_model('etiquetasapp', 'VariedadImprime_GTIN').objects.using(alias)
    reglas = apps.get_model('etiquetasapp', 'ReglaCodigoBolsa').objects.using(alias)
    nuevas = 0
    for numero, embalaje, codigo, variedades in EXCEPCIONES:
        candidatos = list(gtins.filter(gtin=numero, peso_fijo=False).values_list('pk', flat=True)[:2])
        tipo = embalajes.filter(dato=embalaje).values_list('pk', flat=True).first()
        if len(candidatos) != 1 or not tipo:
            continue
        gtin = candidatos[0]
        for interno, nombre in variedades:
            enlace = enlaces.filter(
                gtin_id=gtin, variedad_imprime__var_interno=interno, variedad_imprime__dato=nombre,
            ).values_list('pk', flat=True).first()
            if enlace:
                _, creado = reglas.get_or_create(
                    gtin_id=gtin, tipo_embalaje_id=tipo, enlace_variedad_id=enlace, activo=True,
                    defaults={'codigo': codigo},
                )
                nuevas += creado
    if nuevas:
        versiones = apps.get_model('etiquetasapp', 'VersionCatalogoPTI').objects.using(alias)
        versiones.filter(pk=1).update(
            revision=F('revision') + 1, revision_pti=F('revision_pti') + 1, modificado_en=timezone.now(),
        )


class Migration(migrations.Migration):
    dependencies = [('etiquetasapp', '0026_reglas_codigo_bolsa')]
    operations = [migrations.RunPython(cargar_excepciones, migrations.RunPython.noop)]
