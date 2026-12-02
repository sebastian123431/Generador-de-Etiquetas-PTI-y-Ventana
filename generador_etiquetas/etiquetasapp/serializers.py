from rest_framework import serializers
from .models import (
    Productor,
    Variedad,
    Lote,
    Ubicacion,
    Packing,
    TipoEmbalaje,
    Calibre,
    GTIN,
    SDP,
    Peso,
    CategoriaSAG,
    Color,
    VariedadImprime_GTIN,
    Recibidor,
    Cantidad_Cajas,
    variedad_citrico,
    packing_citrico,
    calibre_citrico,
    tipo_embalaje_citrico,
    recibidor_citrico,
    productor_citrico,
    cantidad_cajas_citrico,
)


class VariedadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Variedad
        fields = ["id", "dato", "activo"]

    def validate_dato(self, dato):
        return Variedad._meta.get_field('dato').clean(dato, self.instance)


class LoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lote
        fields = ["id", "dato", "activo"]

class UbicacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ubicacion
        fields = ["id", "region", "provincia", "comuna", "gln", "ggn", "activo"]

class ProductorSerializer(serializers.ModelSerializer):
    ubicacion_detalle = UbicacionSerializer(source='ubicacion', read_only=True)

    class Meta:
        model = Productor
        fields = ["id", "dato", "CSG", "ubicacion", "ubicacion_detalle", "activo"]

class PackingSerializer(serializers.ModelSerializer):
    ubicacion_detalle = UbicacionSerializer(source='ubicacion', read_only=True)
    
    class Meta:
        model = Packing
        fields = ["id", "dato", "codigo_sector", "csp", "activo", "ubicacion", "ubicacion_detalle"]

class TipoEmbalajeSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoEmbalaje
        fields = ["id", "dato", "activo", "peso_fijo", "omitir_codigo_bolsa"]

class CalibreSerializer(serializers.ModelSerializer):
    class Meta:
        model = Calibre
        fields = ["id", "dato", "activo", "solo_ventana_uva"]

class GTINSerializer(serializers.ModelSerializer):
    class Meta:
        model = GTIN
        fields = ["id", "gtin", "plu", "cod_bolsa", "activo", "peso_fijo"]

class SDPSerializer(serializers.ModelSerializer):
    class Meta:
        model = SDP
        fields = ["id", "dato", "ubicacion", "activo"]

class PesoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Peso
        fields = ["id", "dato", "activo"]

class CategoriaSAGSerializer(serializers.ModelSerializer):
    class Meta:
        model = CategoriaSAG
        fields = ["id", "nombre", "orden"]

class ColorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Color
        fields = ["id", "nombre", "descripcion", "activo"]


# Serializer para la tabla intermedia VariedadImprime_GTIN
class VariedadImprimeGTINSerializer(serializers.ModelSerializer):
    class Meta:
        model = VariedadImprime_GTIN
        fields = ["id", "variedad_imprime", "gtin", "creado_en", "actualizado_en"]

# Serializer para la tabla intermedia VariedadVariedadImprime_variedad
from .models import VariedadVariedadImprime_variedad, Trazabilidad, VariedadImprime

class VariedadVariedadImprimeVariedadSerializer(serializers.ModelSerializer):
    class Meta:
        model = VariedadVariedadImprime_variedad
        fields = ["id", "variedad", "variedad_imprime"]

# Serializer para la tabla de trazabilidad
class TrazabilidadSerializer(serializers.ModelSerializer):
    color = serializers.PrimaryKeyRelatedField(queryset=Color.objects.all())

    class Meta:
        model = Trazabilidad
        fields = ["id", "productor", "variedad", "lote", "sdp", "color", "variedad_imprime", "creado_en", "actualizado_en"]

# Serializer para VariedadImprime
class VariedadImprimeSerializer(serializers.ModelSerializer):
    class Meta:
        model = VariedadImprime
        fields = ["id", "var_interno", "dato", "activo", "peso_fijo"]




class RecibidorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Recibidor
        fields = ["id", "dato", "activo"]


# Serializer para Cantidad_Cajas
class CantidadCajasSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cantidad_Cajas
        fields = ["id", "cantidad", "activo"]


class VariedadCitricoSerializer(serializers.ModelSerializer):
    class Meta:
        model = variedad_citrico
        fields = ["id", "variedad", "numero_interno", "activo"]


class PackingCitricoSerializer(serializers.ModelSerializer):
    class Meta:
        model = packing_citrico
        fields = ["id", "packing", "csp", "activo"]


class CalibreCitricoSerializer(serializers.ModelSerializer):
    class Meta:
        model = calibre_citrico
        fields = ["id", "dato", "activo"]


class TipoEmbalajeCitricoSerializer(serializers.ModelSerializer):
    class Meta:
        model = tipo_embalaje_citrico
        fields = ["id", "tipo_embalaje", "activo"]


class RecibidorCitricoSerializer(serializers.ModelSerializer):
    class Meta:
        model = recibidor_citrico
        fields = ["id", "recibidor", "activo"]


class ProductorCitricoSerializer(serializers.ModelSerializer):
    class Meta:
        model = productor_citrico
        fields = ["id", "dato", "CSG", "activo"]


class CantidadCajasCitricoSerializer(serializers.ModelSerializer):
    class Meta:
        model = cantidad_cajas_citrico
        fields = ["id", "cantidad_cajas", "activo"]
