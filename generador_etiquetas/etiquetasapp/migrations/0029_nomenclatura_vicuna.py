from django.db import migrations
from django.db.models import F
from django.utils import timezone


def corregir_nombres(apps, schema_editor):
    alias = schema_editor.connection.alias
    variedades = apps.get_model('etiquetasapp', 'Variedad').objects.using(alias)
    impresiones = apps.get_model('etiquetasapp', 'VariedadImprime').objects.using(alias)
    trazas = apps.get_model('etiquetasapp', 'Trazabilidad').objects.using(alias)
    enlaces = apps.get_model('etiquetasapp', 'VariedadVariedadImprime_variedad').objects.using(alias)

    cambios = 0
    if not variedades.filter(dato='INIAGRAPE-ONE (MAYLEN)').exists():
        cambios += variedades.filter(dato='INIA GRAPES ONE').update(dato='INIAGRAPE-ONE (MAYLEN)')
    if not impresiones.filter(var_interno='53', dato='Sugrafiftyfour - Applause™').exists():
        cambios += impresiones.filter(var_interno='53', dato='Sugrafiftyfour - Applause ™').update(
            dato='Sugrafiftyfour - Applause™',
        )

    anterior = variedades.filter(dato='Autumn Crisp', activo=True).first()
    canonica = variedades.filter(dato='AUTUMN CRISP', activo=True).first()
    if anterior and canonica and not (
        trazas.filter(variedad=canonica).exists() or enlaces.filter(variedad=canonica).exists()
    ):
        trazas.filter(variedad=anterior).update(variedad=canonica)
        enlaces.filter(variedad=anterior).update(variedad=canonica)
        cambios += variedades.filter(pk=anterior.pk).update(activo=False)

    if cambios:
        versiones = apps.get_model('etiquetasapp', 'VersionCatalogoPTI').objects.using(alias)
        versiones.filter(pk=1).update(
            revision=F('revision') + 1, revision_pti=F('revision_pti') + 1,
            revision_ventana_uva=F('revision_ventana_uva') + 1, modificado_en=timezone.now(),
        )


class Migration(migrations.Migration):
    dependencies = [('etiquetasapp', '0028_gtin_unico_por_modalidad')]
    operations = [migrations.RunPython(corregir_nombres, migrations.RunPython.noop)]
