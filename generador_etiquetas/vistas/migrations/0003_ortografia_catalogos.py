from django.db import migrations
from django.db.models import F
from django.utils import timezone


CORRECCIONES = (
    ('Peso', 'dato', '18 lb - 8.2 kg', '18 lb - 8,2 kg'),
    ('Packing', 'dato', 'P. La Compañia Terreno', 'P. La Compañía Terreno'),
    ('Variedad', 'dato', 'Sweet Celebration', 'SWEET CELEBRATION'),
    ('Variedad', 'dato', 'Sweet Globe', 'SWEET GLOBE'),
    ('Variedad', 'dato', 'Timco', 'TIMCO'),
    ('Variedad', 'dato', 'Sugrafiftyfour (Applause)', 'SUGRAFIFTYFOUR (APPLAUSE)'),
    ('Variedad', 'dato', 'Arra 29', 'ARRA 29'),
    ('Variedad', 'dato', 'Sufrafiftythree (Ruby Rush)', 'SUGRAFIFTYTHREE (RUBY RUSH)'),
    ('Variedad', 'dato', 'Sweet Favors', 'SWEET FAVORS'),
    ('Variedad', 'dato', 'Inia Grapes One', 'INIA GRAPES ONE'),
    ('Variedad', 'dato', 'Krissy', 'KRISSY'),
    ('Variedad', 'dato', 'Arra 15', 'ARRA 15'),
    ('Variedad', 'dato', 'ARDThirtyfive (Fire Crunch)', 'ARD THIRTYFIVE (FIRE CRUNCH)'),
    ('Variedad', 'dato', 'Great Green', 'GREAT GREEN'),
    ('VariedadImprime', 'dato', 'Tabless Grapes, Green Seedless', 'Table Grapes, Green Seedless'),
    ('VariedadImprime', 'dato', 'Sugrathirtyfive-_Autumn Crisp®', 'Sugrathirtyfive - Autumn Crisp®'),
    ('Color', 'descripcion', 'los Pimimientos', 'Los Pimientos'),
    ('Color', 'descripcion', 'variedad desconocida los pimientos', 'Variedad desconocida de Los Pimientos'),
    ('Color', 'descripcion', 'LA COMPAÑIA', 'LA COMPAÑÍA'),
    ('variedad_citrico', 'variedad', 'oronule', 'ORONULE'),
    ('packing_citrico', 'packing', 'huancara', 'HUANCARA'),
    ('packing_citrico', 'packing', 'tambito', 'TAMBITO'),
    ('packing_citrico', 'packing', 'RIO BLANCO COQUIMBO', 'RÍO BLANCO COQUIMBO'),
    ('packing_citrico', 'packing', 'COMPAÑIA FRIGORIFICA DEL NORTE SPA', 'COMPAÑÍA FRIGORÍFICA DEL NORTE SPA'),
    ('recibidor_citrico', 'recibidor', 'new york', 'NEW YORK'),
    ('tipo_embalaje_citrico', 'tipo_embalaje', 'cruzado', 'CRUZADO'),
)


def aplicar(apps, schema_editor, reversa=False):
    alias = schema_editor.connection.alias
    modulos = set()
    for modelo, atributo, previo, corregido in CORRECCIONES:
        if reversa:
            previo, corregido = corregido, previo
        tabla = apps.get_model('etiquetasapp', modelo)
        registros = tabla.objects.using(alias)
        origen = registros.filter(**{atributo: previo})
        if tabla._meta.get_field(atributo).unique and registros.filter(**{atributo: corregido}).exists():
            continue
        if modelo == 'VariedadImprime':
            duplicados = registros.filter(dato=corregido).values_list('var_interno', flat=True)
            origen = origen.exclude(var_interno__in=duplicados)
        if origen.update(**{atributo: corregido}):
            if modelo.endswith('_citrico'):
                modulos.add('ventana_citrico')
            elif modelo == 'Color':
                modulos.add('pti')
            else:
                modulos.update(('pti', 'ventana_uva'))

    Instalacion = apps.get_model('etiquetasapp', 'InstalacionPTI')
    if modulos and Instalacion.objects.using(alias).exists():
        Version = apps.get_model('etiquetasapp', 'VersionCatalogoPTI')
        Mensaje = apps.get_model('etiquetasapp', 'MensajeActualizacion')
        incrementos = {f'revision_{modulo}': F(f'revision_{modulo}') + 1 for modulo in modulos}
        versiones = Version.objects.using(alias).filter(pk=1)
        if versiones.update(revision=F('revision') + 1, modificado_en=timezone.now(), **incrementos):
            version = versiones.get()
            for modulo in sorted(modulos):
                Mensaje.objects.using(alias).create(
                    modulo=modulo,
                    revision=getattr(version, f'revision_{modulo}'),
                    detalle='Se ajustó la escritura de datos del catálogo a la referencia de Voice Pick Code.',
                )


def revertir(apps, schema_editor):
    aplicar(apps, schema_editor, reversa=True)


class Migration(migrations.Migration):
    dependencies = [
        ('vistas', '0002_orden_catalogo'),
        ('etiquetasapp', '0025_instalacionpti_mensajes_vistos_hasta_and_more'),
    ]
    operations = [migrations.RunPython(aplicar, revertir)]
