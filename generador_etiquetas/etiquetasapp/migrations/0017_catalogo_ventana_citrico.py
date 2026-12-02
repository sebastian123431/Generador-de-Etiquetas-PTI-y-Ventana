from django.db import migrations, models


def cargar_catalogo_original(apps, schema_editor):
    alias = schema_editor.connection.alias

    def cargar(modelo, campo, nombre, **campos):
        catalogo = apps.get_model("etiquetasapp", modelo).objects.using(alias)
        if not catalogo.filter(**{f"{campo}__iexact": nombre}).exists():
            catalogo.create(**{campo: nombre}, **campos)

    # Listas de frm_generadorVentana_Citricos en Voice Pick Code.
    for nombre, csg in (
        ("El Tambito", "119072"),
        ("Huancara", "106957"),
        ("La Estancia", "166251"),
        ("El Guanaco", "151976"),
    ):
        cargar("productor_citrico", "dato", nombre, CSG=csg)

    packings = apps.get_model("etiquetasapp", "packing_citrico").objects.using(alias)
    for nombre, csp in (
        ("RIO BLANCO COQUIMBO", 121224),
        ("COMPAÑIA FRIGORIFICA DEL NORTE SPA", 155359),
    ):
        cargar("packing_citrico", "packing", nombre, csp=csp)
        packings.filter(packing__iexact=nombre, csp__isnull=True).update(csp=csp)

    for nombre in (
        "SUN PACIFIC", "HALO", "KOPKE", "PACIFIC TRELLIS", "PROCITRUS", "SIERRA PRODUCE", "WONDERFULL",
    ):
        cargar("recibidor_citrico", "recibidor", nombre)

    for numero, nombre in enumerate(("ORONULE", "OROGRANDE", "CLEMENULE", "TANGO"), start=1):
        cargar("variedad_citrico", "variedad", nombre, numero_interno=str(numero))

    for nombre in (
        "CG145A", "CG150A", "CG163A", "CG150S", "CG163S",
        "CG145APM", "CG150APM", "CG163APM", "CG150SPM", "CG163SPM",
    ):
        cargar("tipo_embalaje_citrico", "tipo_embalaje", nombre)

    for cantidad in ("65", "70", "72"):
        cargar("cantidad_cajas_citrico", "cantidad_cajas", cantidad)

    for calibre in ("1", "2", "3", "4", "5", "5A", "1XX", "1X"):
        cargar("calibre_citrico", "dato", calibre)


class Migration(migrations.Migration):
    dependencies = [("etiquetasapp", "0016_packing_codigo_sector")]

    operations = [
        migrations.AddField(
            model_name="packing_citrico",
            name="csp",
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="calibre_citrico",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("dato", models.CharField(max_length=50, unique=True)),
                ("activo", models.BooleanField(default=True)),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.RunPython(cargar_catalogo_original, migrations.RunPython.noop),
    ]
