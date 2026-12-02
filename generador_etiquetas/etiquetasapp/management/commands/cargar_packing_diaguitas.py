from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from etiquetasapp.models import Packing, Ubicacion


class Command(BaseCommand):
    help = 'Publica el packing de Diaguitas en el catálogo de Vicuña.'

    @transaction.atomic
    def handle(self, *args, **options):
        # Voice Pick Code asigna al sector 147 el CSP 117471 y el origen de Vicuña.
        origen = dict(
            region='Coquimbo', provincia='Elqui', comuna='Vicuña',
            gln='7808771800019', ggn='4049928844026', activo=True,
        )
        ubicacion = Ubicacion.objects.filter(**origen).order_by('pk').first()
        if ubicacion is None:
            ubicacion = Ubicacion.objects.create(**origen)

        datos = dict(
            dato='P. Diaguitas', codigo_sector='147', csp=117471,
            ubicacion_id=ubicacion.pk, activo=True,
        )
        try:
            packing, creado = Packing.objects.filter(
                Q(dato__iexact=datos['dato']) | Q(codigo_sector=datos['codigo_sector'], csp=datos['csp'])
            ).get_or_create(defaults=datos)
        except Packing.MultipleObjectsReturned as exc:
            raise CommandError('Hay más de un packing asociado a Diaguitas. Revisa esos registros antes de publicar.') from exc

        if creado:
            self.stdout.write(self.style.SUCCESS('Se agregó 147 P. Diaguitas al catálogo de Vicuña.'))
            return

        cambios = [campo for campo, valor in datos.items() if getattr(packing, campo) != valor]
        if cambios:
            for campo in cambios:
                setattr(packing, campo, datos[campo])
            packing.save(update_fields=cambios)
            self.stdout.write(self.style.SUCCESS('Se actualizó 147 P. Diaguitas en el catálogo de Vicuña.'))
            return

        self.stdout.write('147 P. Diaguitas ya está publicado en el catálogo de Vicuña.')
