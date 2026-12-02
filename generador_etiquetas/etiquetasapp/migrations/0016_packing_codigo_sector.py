from django.db import migrations, models


def cargar_codigos_originales(apps, schema_editor):
    Packing = apps.get_model("etiquetasapp", "Packing")
    # El CSP identifica el registro exacto en la lista del Voice Pick Code.
    codigos_por_csp = {
        107134: "126",
        107135: "127",
        176837: "128",
        176838: "129",
        176839: "130",
        176840: "131",
        176841: "132",
        3101432: "146",
    }
    packings = Packing.objects.using(schema_editor.connection.alias)
    for csp, codigo_sector in codigos_por_csp.items():
        packings.filter(csp=csp, codigo_sector="").update(codigo_sector=codigo_sector)


class Migration(migrations.Migration):
    dependencies = [("etiquetasapp", "0015_categoriasag_orden_and_ordering")]

    operations = [
        migrations.AddField(
            model_name="packing",
            name="codigo_sector",
            field=models.CharField("Código de sector", max_length=12, blank=True),
        ),
        migrations.RunPython(cargar_codigos_originales, migrations.RunPython.noop),
    ]
