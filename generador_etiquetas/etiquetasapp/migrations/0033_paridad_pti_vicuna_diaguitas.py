from django.db import migrations, models


NUEVOS_RECIBIDORES = (
    'HILLFRESH INTERNATIONAL',
    'JSC AUGMA',
    'LÓCUSTON S.A.',
    'MACHADO, PEREIRA E*CIA.*LTDA.',
    'N.F.S A/S',
    'OGL LIDL',
    'PREPWORLD',
    'SILVESTRIN FRUTAS LTDA',
    'SUN PACIFIC (WC)',
)

VARIEDADES_RED_SEEDLESS_FIJO = (
    ('00', "Red Seedless 'Unknown Variety'"),
    ('00', 'ARD Thirtyfive - Arra Fire Crunch™'),
    ('15', 'Sheegene 20'),
    ('15', 'Sheegene 20 - Allison™'),
    ('17', 'Sheegene 13'),
    ('17', 'Sheegene 13 - Timco™'),
    ('21', 'Sheegene 12'),
    ('21', 'Sheegene 12 - Krissy™'),
    ('27', 'Arratwentynine - Arra29'),
    ('32', 'IFG Three - Sweet Celebration™'),
    ('35', 'IFG Nineteen - Candy Hearts™'),
)

VARIEDADES_BLACK_SEEDLESS_FIJO = (
    ('00', "Black Seedless 'Unknown Variety'"),
    ('16', 'Iniagrape-one cv.'),
    ('31', 'IFG Sixteen - Sweet Favors™'),
    ('91', 'Maylen® (Iniagrape-one cv.)'),
)


def aplicar_paridad_pti(apps, schema_editor):
    Peso = apps.get_model('etiquetasapp', 'Peso')
    TipoEmbalaje = apps.get_model('etiquetasapp', 'TipoEmbalaje')
    Cantidad_Cajas = apps.get_model('etiquetasapp', 'Cantidad_Cajas')
    Recibidor = apps.get_model('etiquetasapp', 'Recibidor')
    GTIN = apps.get_model('etiquetasapp', 'GTIN')
    VariedadImprime = apps.get_model('etiquetasapp', 'VariedadImprime')
    VariedadImprime_GTIN = apps.get_model('etiquetasapp', 'VariedadImprime_GTIN')
    Ubicacion = apps.get_model('etiquetasapp', 'Ubicacion')
    Packing = apps.get_model('etiquetasapp', 'Packing')
    VersionCatalogoPTI = apps.get_model('etiquetasapp', 'VersionCatalogoPTI')

    # Solo poblar datos de catálogo si el catálogo ya existe en BD (evita contaminar test DB vacía).
    tiene_catalogo = (
        Ubicacion.objects.exists()
        or Recibidor.objects.exists()
        or TipoEmbalaje.objects.exists()
        or GTIN.objects.exists()
    )
    if not tiene_catalogo:
        return

    # 1. Asegurar Vicuña y 147 P. Diaguitas con todos sus campos activos.
    vicuna, _ = Ubicacion.objects.get_or_create(
        region='Coquimbo',
        provincia='Elqui',
        comuna='Vicuña',
        defaults={'gln': '7808771800019', 'ggn': '4049928844026', 'activo': True},
    )
    if not vicuna.activo:
        vicuna.activo = True
        vicuna.save(update_fields=['activo'])

    Packing.objects.update_or_create(
        dato='P. Diaguitas',
        defaults={
            'codigo_sector': '147',
            'csp': 117471,
            'localidad': 'Diaguitas',
            'direccion': 'Ruta D-41 km 70, cruce Diaguitas',
            'ubicacion': vicuna,
            'activo': True,
        },
    )

    # 2. Catálogos globales faltantes y regla omitir_codigo_bolsa en BD.
    Peso.objects.get_or_create(dato='9 kg', defaults={'activo': True})
    Cantidad_Cajas.objects.get_or_create(cantidad='108', defaults={'activo': True})

    TipoEmbalaje.objects.filter(dato__iexact='GRANEL').update(omitir_codigo_bolsa=True)
    bwr, creado_bwr = TipoEmbalaje.objects.get_or_create(
        dato='BWR',
        defaults={'activo': True, 'peso_fijo': False, 'omitir_codigo_bolsa': True},
    )
    if not creado_bwr and (not bwr.activo or not bwr.omitir_codigo_bolsa):
        bwr.activo = True
        bwr.omitir_codigo_bolsa = True
        bwr.save(update_fields=['activo', 'omitir_codigo_bolsa'])

    # 3. Recibidores de PTI\Recibidor.xml (112 activos).
    ardzhies = Recibidor.objects.filter(dato='ARDZHIES').first()
    if ardzhies and not Recibidor.objects.filter(dato='ARDZHIES LLC').exists():
        ardzhies.dato = 'ARDZHIES LLC'
        ardzhies.activo = True
        ardzhies.save(update_fields=['dato', 'activo'])
    else:
        Recibidor.objects.get_or_create(dato='ARDZHIES LLC', defaults={'activo': True})

    for nombre in NUEVOS_RECIBIDORES:
        obj, creado = Recibidor.objects.get_or_create(dato=nombre, defaults={'activo': True})
        if not creado and not obj.activo:
            obj.activo = True
            obj.save(update_fields=['activo'])

    # 4. GTINs: corregir typo 17808771840237, desactivar 082757500125 (12 dígitos), asegurar 0827575001283 y enlaces faltantes.
    GTIN.objects.filter(gtin='17808771840237', cod_bolsa='788771840237').update(cod_bolsa='7808771840237')
    GTIN.objects.filter(gtin='082757500125', activo=True).update(activo=False)
    GTIN.objects.get_or_create(
        gtin='0827575001283',
        peso_fijo=True,
        defaults={'plu': '', 'cod_bolsa': '827575001283', 'activo': True},
    )

    gtin_red, _ = GTIN.objects.get_or_create(
        gtin='17808771800019',
        peso_fijo=True,
        defaults={'plu': '', 'cod_bolsa': '7808771800019', 'activo': True},
    )
    for var_interno, dato in VARIEDADES_RED_SEEDLESS_FIJO:
        vi = VariedadImprime.objects.filter(var_interno=var_interno, dato=dato).first()
        if vi:
            VariedadImprime_GTIN.objects.get_or_create(variedad_imprime=vi, gtin=gtin_red)

    gtin_black, _ = GTIN.objects.get_or_create(
        gtin='17808771840560',
        peso_fijo=True,
        defaults={'plu': '', 'cod_bolsa': '7808771840565', 'activo': True},
    )
    for var_interno, dato in VARIEDADES_BLACK_SEEDLESS_FIJO:
        vi = VariedadImprime.objects.filter(var_interno=var_interno, dato=dato).first()
        if vi:
            VariedadImprime_GTIN.objects.get_or_create(variedad_imprime=vi, gtin=gtin_black)

    # 5. Incrementar revisión para que los clientes sincronicen estos catálogos.
    version = VersionCatalogoPTI.objects.filter(pk=1).first()
    if version:
        version.revision += 1
        version.revision_pti += 1
        version.revision_ventana_uva += 1
        version.save(update_fields=['revision', 'revision_pti', 'revision_ventana_uva'])


class Migration(migrations.Migration):

    dependencies = [
        ('etiquetasapp', '0032_datos_locales_packing'),
    ]

    operations = [
        migrations.AddField(
            model_name='tipoembalaje',
            name='omitir_codigo_bolsa',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(aplicar_paridad_pti, migrations.RunPython.noop),
    ]

