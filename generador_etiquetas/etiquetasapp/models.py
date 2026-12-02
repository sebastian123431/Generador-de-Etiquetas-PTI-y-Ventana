from django.conf import settings
from django.db import models
from django.core.validators import RegexValidator
# Modelo GTIN

class Ubicacion(models.Model):
    region = models.CharField(max_length=80, blank=True, default="")
    provincia = models.CharField(max_length=80, blank=True, default="")
    comuna = models.CharField(max_length=80, blank=True, default="")
    gln = models.CharField(max_length=20, blank=True, default="")
    ggn = models.CharField(max_length=20, blank=True, default="")
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["region", "provincia", "comuna"]
        verbose_name = "Ubicación"
        verbose_name_plural = "Ubicaciones"

    def __str__(self):
        partes = []
        if self.comuna:
            partes.append(self.comuna)
        if self.provincia:
            partes.append(self.provincia)
        if self.region:
            partes.append(self.region)
        return ", ".join(partes) if partes else f"Ubicación #{self.id}"




class GTIN(models.Model):
    gtin = models.CharField(max_length=50, blank=True, default="")
    plu = models.CharField(max_length=50, blank=True, default="")     
    cod_bolsa = models.CharField(max_length=50, blank=True, default="") 
    activo = models.BooleanField(default=True)
    peso_fijo = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['gtin', 'peso_fijo'],
                condition=~models.Q(gtin=''),
                name='uq_gtin_codigo_modalidad',
            ),
        ]

    def __str__(self):
        return self.gtin or f"PLU {self.plu}"
    
# Tabla intermedia entre VariedadImprime y GTIN
class VariedadImprime_GTIN(models.Model):
    variedad_imprime = models.ForeignKey('VariedadImprime', on_delete=models.CASCADE, related_name='gtins')
    gtin = models.ForeignKey('GTIN', on_delete=models.CASCADE, related_name='variedades_imprime')
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("variedad_imprime", "gtin")
        verbose_name = "Variedad Imprime - GTIN"
        verbose_name_plural = "Variedades Imprime - GTIN"

    def __str__(self):
        return f"{self.variedad_imprime} - {self.gtin}"


class ReglaCodigoBolsa(models.Model):
    gtin = models.ForeignKey(GTIN, on_delete=models.CASCADE, related_name='reglas_bolsa')
    tipo_embalaje = models.ForeignKey('TipoEmbalaje', on_delete=models.CASCADE)
    enlace_variedad = models.ForeignKey(VariedadImprime_GTIN, on_delete=models.CASCADE, null=True, blank=True)
    codigo = models.CharField(max_length=50, validators=[
        RegexValidator(r'\A[0-9]*[1-9][0-9]*\Z', 'Escribe un código de bolsa válido con los ceros iniciales.'),
    ])
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'excepción de código de bolsa'
        constraints = [
            models.UniqueConstraint(
                fields=['gtin', 'tipo_embalaje'], condition=models.Q(activo=True, enlace_variedad__isnull=True),
                name='uq_bolsa_activa_embalaje',
            ),
            models.UniqueConstraint(
                fields=['gtin', 'tipo_embalaje', 'enlace_variedad'],
                condition=models.Q(activo=True, enlace_variedad__isnull=False),
                name='uq_bolsa_activa_variedad',
            ),
        ]

    def __str__(self):
        return f'{self.gtin} / {self.tipo_embalaje} / {self.codigo}'


# Tabla intermedia entre Variedad y VariedadImprime
class VariedadVariedadImprime_variedad(models.Model):
    variedad = models.ForeignKey('Variedad', on_delete=models.CASCADE)
    variedad_imprime = models.ForeignKey('VariedadImprime', on_delete=models.CASCADE)

    class Meta:
        unique_together = ("variedad", "variedad_imprime")
        verbose_name = "Variedad - Variedad Imprime"
        verbose_name_plural = "Variedades - Variedades Imprime"

    def __str__(self):
        return f"{self.variedad} - {self.variedad_imprime}"

# Tabla de trazabilidad con los campos solicitados
class Trazabilidad(models.Model):
    productor = models.ForeignKey('Productor', on_delete=models.CASCADE)
    variedad = models.ForeignKey('Variedad', on_delete=models.CASCADE)
    lote = models.ForeignKey('Lote', on_delete=models.CASCADE)
    sdp = models.ForeignKey('SDP', on_delete=models.CASCADE)
    color = models.ForeignKey('Color', on_delete=models.CASCADE, null=True, blank=True)
    variedad_imprime = models.ForeignKey('VariedadImprime', on_delete=models.CASCADE)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("productor", "variedad", "lote", "sdp", "color", "variedad_imprime")
        verbose_name = "Trazabilidad"
        verbose_name_plural = "Trazabilidades"

    def __str__(self):
        return f"{self.productor} - {self.variedad} - {self.lote} - {self.sdp} - {self.color} - {self.variedad_imprime}"
from django.db import models

class VariedadImprime(models.Model):
    var_interno = models.CharField(max_length=2)   # "11", "20", etc
    dato = models.CharField(max_length=100)        # "Arrafifteen - Arra15"
    activo = models.BooleanField(default=True)
    peso_fijo = models.BooleanField(default=False)

    class Meta:
        ordering = ["var_interno", "dato"]
        constraints = [
            models.UniqueConstraint(fields=["var_interno", "dato"], name="uq_variedadimprime_interno_dato")
        ]

    def __str__(self):
        # para que el combo siga mostrando como antes
        return f"{self.var_interno} {self.dato}"


class Productor(models.Model):
    dato = models.CharField(max_length=120, unique=True)
    CSG = models.CharField(max_length=20, blank=True, default="")
    ubicacion = models.ForeignKey('Ubicacion', on_delete=models.SET_NULL, null=True, blank=True, related_name='productores')
    activo = models.BooleanField(default=True)

    def __str__(self):
        return self.dato

class NombreVariedadField(models.CharField):
    def to_python(self, value):
        nombre = super().to_python(value)
        return nombre.strip().upper() if nombre is not None else None

    def pre_save(self, model_instance, add):
        nombre = self.to_python(super().pre_save(model_instance, add))
        setattr(model_instance, self.attname, nombre)
        return nombre


class Variedad(models.Model):
    dato = NombreVariedadField(max_length=80, unique=True)
    activo = models.BooleanField(default=True)

    def __str__(self):
        return self.dato

class Lote(models.Model):
    dato = models.CharField(max_length=50, unique=True)
    activo = models.BooleanField(default=True)

    def __str__(self):
        return self.dato



class Packing(models.Model):
    dato = models.CharField(max_length=120, unique=True)
    activo = models.BooleanField(default=True)
    csp = models.BigIntegerField(null=True, blank=True)  # Campo para CSP
    codigo_sector = models.CharField("Código de sector", max_length=12, blank=True)
    ubicacion = models.ForeignKey('Ubicacion', on_delete=models.SET_NULL, null=True, blank=True, related_name='packings')

    class Meta:
        ordering = ["dato"]

    def __str__(self):
        return self.dato


class TipoEmbalaje(models.Model):
    dato = models.CharField(max_length=120, unique=True)
    activo = models.BooleanField(default=True)
    peso_fijo = models.BooleanField(default=False)  # Indica si es embalaje de peso fijo
    omitir_codigo_bolsa = models.BooleanField(default=False)  # Oculta PLU y código de bolsa en PTI (ej. GRANEL, BWR)

    class Meta:
        ordering = ["dato"]

    def __str__(self):
        return self.dato

class Calibre(models.Model):
    dato = models.CharField(max_length=80, unique=True)
    activo = models.BooleanField(default=True)
    solo_ventana_uva = models.BooleanField(default=False)

    class Meta:
        ordering = ["dato"]

    def __str__(self):
        return self.dato

class SDP(models.Model):
    """Suspected Disease Pathogen - Codigo de sanidad"""
    dato = models.CharField(max_length=100, unique=True)
    activo = models.BooleanField(default=True)
    ubicacion = models.ForeignKey('Ubicacion', on_delete=models.SET_NULL, null=True, blank=True, related_name='sdps')


    def __str__(self):
        return self.dato

class Peso(models.Model):
    dato = models.CharField(max_length=50, unique=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["dato"]
        verbose_name = "Peso"
        verbose_name_plural = "Pesos"

    def __str__(self):
        return self.dato

class CategoriaSAG(models.Model):
    nombre = models.CharField(max_length=50, unique=True)
    orden = models.PositiveIntegerField(default=0, db_index=True, verbose_name="Orden")

    class Meta:
        ordering = ['orden', 'nombre']
        verbose_name = "Categoría SAG"
        verbose_name_plural = "Categorías SAG"

    def __str__(self):
        return self.nombre

class Color(models.Model):
    nombre = models.CharField(max_length=50)
    descripcion = models.CharField(max_length=120, blank=True)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Color"
        verbose_name_plural = "Colores"

    def __str__(self):
        return self.nombre


class Recibidor(models.Model):
    dato = models.CharField(max_length=200, unique=True)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "recibidor"
        ordering = ["dato"]

    def __str__(self):
        return self.dato

class Cantidad_Cajas(models.Model):
    cantidad = models.CharField(max_length=50, unique=True)
    activo = models.BooleanField(default=True)

    def __str__(self):
        return self.cantidad
    
    

class variedad_citrico(models.Model):
    variedad = models.CharField(max_length=80, unique=True)
    numero_interno = models.CharField(max_length=2)   # "11", "20", etc
    activo = models.BooleanField(default=True)



    def __str__(self):
        return self.variedad
    
    
class packing_citrico(models.Model):
    packing = models.CharField(max_length=120, unique=True)
    activo = models.BooleanField(default=True)
    csp = models.BigIntegerField(blank=True, null=True)


    def __str__(self):
        return self.packing


class calibre_citrico(models.Model):
    dato = models.CharField(max_length=50, unique=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.dato
    
    
class tipo_embalaje_citrico(models.Model):
    tipo_embalaje = models.CharField(max_length=120, unique=True)
    activo = models.BooleanField(default=True)



    def __str__(self):
        return self.tipo_embalaje
    
    
class recibidor_citrico(models.Model):
    recibidor = models.CharField(max_length=200, unique=True)
    activo = models.BooleanField(default=True)


    def __str__(self):
        return self.recibidor
    
class productor_citrico(models.Model):
    dato = models.CharField(max_length=120, unique=True)
    CSG = models.CharField(max_length=20, blank=True, default="")
    activo = models.BooleanField(default=True)

    def __str__(self):
        # Defensive: ensure a string is always returned (avoid accidental tuple returns)
        try:
            s = f"{self.dato} {self.CSG}".strip()
            return str(s) if s else str(self.pk)
        except Exception:
            return str(getattr(self, 'dato', '') or getattr(self, 'id', ''))
    
    
    
class cantidad_cajas_citrico(models.Model):
    cantidad_cajas = models.CharField(max_length=50, unique=True)
    activo = models.BooleanField(default=True)

    

    def __str__(self):
        return self.cantidad_cajas


class VersionCatalogoPTI(models.Model):
    revision = models.PositiveBigIntegerField(default=1)
    revision_pti = models.PositiveBigIntegerField(default=1)
    revision_ventana_uva = models.PositiveBigIntegerField(default=1)
    revision_ventana_citrico = models.PositiveBigIntegerField(default=1)
    modificado_en = models.DateTimeField(auto_now=True)


class InstalacionPTI(models.Model):
    id = models.UUIDField(primary_key=True, editable=False)
    equipo = models.CharField(max_length=100)
    revision_aplicada = models.PositiveBigIntegerField(null=True, blank=True)
    revisiones_aplicadas = models.JSONField(default=dict, blank=True)
    en_uso_hasta = models.DateTimeField(null=True, blank=True)
    ultimo_contacto = models.DateTimeField(auto_now=True)
    primer_registro = models.DateTimeField(null=True, blank=True)
    ultimo_ingreso = models.DateTimeField(null=True, blank=True)
    conteo_desde = models.DateTimeField(null=True, blank=True)
    mensajes_vistos_hasta = models.DateTimeField(null=True, blank=True)


class GeneracionEtiqueta(models.Model):
    id = models.UUIDField(primary_key=True, editable=False)
    instalacion = models.ForeignKey(InstalacionPTI, on_delete=models.CASCADE)
    modulo = models.CharField(max_length=20)
    fecha = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["instalacion", "modulo", "fecha"], name="etiqueta_equipo_modulo_fecha")]


class MensajeActualizacion(models.Model):
    modulo = models.CharField(max_length=20)
    revision = models.PositiveBigIntegerField(null=True, blank=True)
    asunto = models.CharField(max_length=120, blank=True, default="")
    detalle = models.TextField(blank=True, default="")
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    publicacion = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    instalacion = models.ForeignKey(InstalacionPTI, null=True, blank=True, on_delete=models.CASCADE)
    fecha = models.DateTimeField(auto_now_add=True)
    retirado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-fecha', '-id']
        constraints = [
            models.UniqueConstraint(fields=['instalacion', 'modulo', 'revision'], name='uq_actualizacion_aplicada'),
        ]


class LecturaMensajeCatalogo(models.Model):
    instalacion = models.ForeignKey(InstalacionPTI, on_delete=models.CASCADE)
    mensaje = models.ForeignKey(MensajeActualizacion, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['instalacion', 'mensaje'], name='uq_lectura_mensaje_equipo'),
        ]


class Temporada(models.Model):
    nombre = models.CharField(max_length=50, unique=True, help_text="Nombre o período (ej: '2026 - 2027')")
    anio_inicio = models.PositiveIntegerField(help_text="Año de inicio (ej: 2026)")
    anio_fin = models.PositiveIntegerField(help_text="Año de término (ej: 2027)")
    activa = models.BooleanField(default=False, help_text="Temporada actualmente en uso")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Temporada"
        verbose_name_plural = "Temporadas"
        ordering = ["-anio_inicio", "-id"]

    def __str__(self):
        return f"{self.nombre} ({'Activa' if self.activa else 'Inactiva'})"

    def save(self, *args, **kwargs):
        if self.activa:
            Temporada.objects.exclude(pk=self.pk).update(activa=False)
        super().save(*args, **kwargs)


class ConsumedNonce(models.Model):
    """Registro persistente de nonces consumidos para evitar replay entre procesos y reinicios."""

    nonce_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.BigIntegerField(db_index=True)

    class Meta:
        verbose_name = "Nonce consumido"
        verbose_name_plural = "Nonces consumidos"


