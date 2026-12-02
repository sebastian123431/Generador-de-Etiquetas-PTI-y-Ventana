from django.db import migrations
from django.db.models import F
from django.utils import timezone


def publicar_orden_compartido(apps, schema_editor):
    versiones = apps.get_model('etiquetasapp', 'VersionCatalogoPTI').objects.using(schema_editor.connection.alias)
    versiones.filter(pk=1).update(
        revision=F('revision') + 1,
        revision_pti=F('revision_pti') + 1,
        revision_ventana_uva=F('revision_ventana_uva') + 1,
        revision_ventana_citrico=F('revision_ventana_citrico') + 1,
        modificado_en=timezone.now(),
    )


class Migration(migrations.Migration):
    dependencies = [('etiquetasapp', '0030_variedad_en_mayusculas')]
    operations = [migrations.RunPython(publicar_orden_compartido, migrations.RunPython.noop)]
