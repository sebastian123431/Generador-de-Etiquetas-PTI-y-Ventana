from django.db import migrations, models
from django.db.models import F
from django.utils import timezone


# Estos calibres figuran en Ventana Uva en PTI/Voice Pick Code.exe (12/03/2026).
CALIBRES_SOLO_VENTANA_UVA = ('R10', 'AA11', 'A22', 'VV33', 'V44', 'DD55', 'D66', 'JJ77', 'J88')

# Los selectores de GTIN del original no ofrecen estos valores.
GTINS_SIN_RESPALDO_EN_SELECTOR = (
    '00010895321002492', '1780877184034', '08060005496457', '17880771840220',
    '178087711834912', '7808771844980', '0827575001283',
)

# Ninguno de los dos catastros de PTI respalda estos cruces de La Compañía.
CRUCES_SIN_RESPALDO = (
    ('SWEET GLOBE', '0120', '62322'),
    ('SWEET GLOBE', '0506', '60233'),
    ('KRISSY', '1315', '62231'),
)


def conciliar_catalogo(apps, schema_editor):
    alias = schema_editor.connection.alias
    calibres = apps.get_model('etiquetasapp', 'Calibre').objects.using(alias)
    gtins = apps.get_model('etiquetasapp', 'GTIN').objects.using(alias)
    trazabilidad = apps.get_model('etiquetasapp', 'Trazabilidad').objects.using(alias)
    versiones = apps.get_model('etiquetasapp', 'VersionCatalogoPTI').objects.using(alias)

    cambios = gtins.filter(gtin__in=GTINS_SIN_RESPALDO_EN_SELECTOR, activo=True).update(activo=False)
    cambios += gtins.filter(gtin='17808771840237', peso_fijo=False, cod_bolsa='788771840237').update(
        cod_bolsa='7808771840237',
    )
    for variedad, lote, sdp in CRUCES_SIN_RESPALDO:
        eliminados, _ = trazabilidad.filter(
            productor__CSG='87197', variedad__dato__iexact=variedad, lote__dato=lote, sdp__dato=sdp,
        ).delete()
        cambios += eliminados

    if calibres.exists():
        for dato in CALIBRES_SOLO_VENTANA_UVA:
            if calibres.filter(dato=dato, activo=True, solo_ventana_uva=True).exists():
                continue
            calibres.update_or_create(dato=dato, defaults={'activo': True, 'solo_ventana_uva': True})
            cambios += 1

    if cambios:
        versiones.get_or_create(pk=1)
        versiones.filter(pk=1).update(
            revision=F('revision') + 1,
            revision_pti=F('revision_pti') + 1,
            revision_ventana_uva=F('revision_ventana_uva') + 1,
            modificado_en=timezone.now(),
        )


class Migration(migrations.Migration):
    dependencies = [('etiquetasapp', '0033_paridad_pti_vicuna_diaguitas')]

    operations = [
        migrations.AddField(
            model_name='calibre',
            name='solo_ventana_uva',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(conciliar_catalogo, migrations.RunPython.noop),
    ]
