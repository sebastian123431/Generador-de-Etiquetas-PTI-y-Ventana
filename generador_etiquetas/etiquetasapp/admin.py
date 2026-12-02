from django import forms
from django.contrib import admin
from .models import (
    Peso, CategoriaSAG, Color, Productor, Variedad, Lote, Ubicacion, Packing,
    TipoEmbalaje, Calibre, GTIN, SDP, VariedadImprime,
    VariedadImprime_GTIN, Trazabilidad, VariedadVariedadImprime_variedad,
    variedad_citrico, packing_citrico, tipo_embalaje_citrico, recibidor_citrico,
    productor_citrico, cantidad_cajas_citrico, calibre_citrico, Recibidor
)

admin.site.register(Peso)
admin.site.register(CategoriaSAG)
admin.site.register(Color)
admin.site.register(Productor)
admin.site.register(Variedad)
admin.site.register(Lote)
admin.site.register(Ubicacion)
admin.site.register(Packing)
admin.site.register(TipoEmbalaje)
admin.site.register(Calibre)
admin.site.register(GTIN)
admin.site.register(SDP)
admin.site.register(VariedadImprime)
admin.site.register(VariedadImprime_GTIN)
admin.site.register(VariedadVariedadImprime_variedad)
admin.site.register(variedad_citrico)
admin.site.register(packing_citrico)
admin.site.register(calibre_citrico)
admin.site.register(tipo_embalaje_citrico)
admin.site.register(recibidor_citrico)
admin.site.register(productor_citrico)
admin.site.register(cantidad_cajas_citrico)
admin.site.register(Recibidor)


class TrazabilidadForm(forms.ModelForm):
    class Meta:
        model = Trazabilidad
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['color'].required = True


@admin.register(Trazabilidad)
class TrazabilidadAdmin(admin.ModelAdmin):
    form = TrazabilidadForm
