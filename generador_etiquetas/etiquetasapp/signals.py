from django.apps import apps
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from .actualizaciones import describir_cambio_catalogo, marcar_cambio_catalogo

from .models import (
    Productor, Variedad, Lote, Packing, TipoEmbalaje, Calibre, GTIN, SDP, Color,
    ConsumedNonce, GeneracionEtiqueta, InstalacionPTI, LecturaMensajeCatalogo, MensajeActualizacion, VersionCatalogoPTI,
)


@receiver([post_save, post_delete], dispatch_uid="pti_revision_catalogo")
def registrar_cambio_catalogo(sender, instance, signal, using, **kwargs):
    # Los modelos históricos de las migraciones usan un registro de aplicaciones separado.
    if kwargs.get("raw") or sender._meta.apps is not apps or sender._meta.app_label != "etiquetasapp":
        return
    if sender in (ConsumedNonce, GeneracionEtiqueta, InstalacionPTI, LecturaMensajeCatalogo,
                  MensajeActualizacion, VersionCatalogoPTI):
        return

    if signal is post_delete:
        accion = "eliminar"
    elif kwargs.get("created"):
        accion = "crear"
    elif kwargs.get("update_fields") == {"activo"}:
        accion = "activar" if instance.activo else "desactivar"
    else:
        accion = "editar"
    marcar_cambio_catalogo(sender, detalle=describir_cambio_catalogo(instance, accion), using=using)


def _build_payload(instance, created):
    model_name = instance._meta.model_name  # nombre del modelo en lowercase
    accion = "crear" if created else "actualizar"

    # Preferir campo 'dato', si no existe usar 'nombre'
    dato_val = getattr(instance, "dato", None)
    if dato_val is None:
        dato_val = getattr(instance, "nombre", "")

    data = {
        "id": instance.pk,
        "dato": dato_val if dato_val is not None else "",
    }

    # Campos opcionales si existen en el modelo
    if hasattr(instance, "activo"):
        data["activo"] = bool(getattr(instance, "activo"))

    if hasattr(instance, "descripcion"):
        desc = getattr(instance, "descripcion", None)
        if desc is not None:
            data["descripcion"] = desc

    # 👇 Compatibilidad con cliente WinForms:
    # usa 'tipo' (no 'type') y valor 'data_update'
    return {
        "tipo": "data_update",
        "entidad": model_name,
        "accion": accion,
        "data": data,
    }


def _send_to_catalogo(payload):
    channel_layer = get_channel_layer()
    if not channel_layer:
        return

    transaction.on_commit(lambda: async_to_sync(channel_layer.group_send)(
        "catalogo",
        {
            "type": "broadcast.message",
            # 👇 el consumer lo lee como event['text']
            "text": payload,
        },
    ))


# Conectar post_save para cada modelo relevante
@receiver(post_save, sender=Productor)
def productor_post_save(sender, instance, created, **kwargs):
    _send_to_catalogo(_build_payload(instance, created))


@receiver(post_save, sender=Variedad)
def variedad_post_save(sender, instance, created, **kwargs):
    _send_to_catalogo(_build_payload(instance, created))


@receiver(post_save, sender=Lote)
def lote_post_save(sender, instance, created, **kwargs):
    _send_to_catalogo(_build_payload(instance, created))


@receiver(post_save, sender=Packing)
def packing_post_save(sender, instance, created, **kwargs):
    _send_to_catalogo(_build_payload(instance, created))


@receiver(post_save, sender=TipoEmbalaje)
def tipo_embalaje_post_save(sender, instance, created, **kwargs):
    _send_to_catalogo(_build_payload(instance, created))


@receiver(post_save, sender=Calibre)
def calibre_post_save(sender, instance, created, **kwargs):
    _send_to_catalogo(_build_payload(instance, created))


@receiver(post_save, sender=GTIN)
def gtin_post_save(sender, instance, created, **kwargs):
    _send_to_catalogo(_build_payload(instance, created))


@receiver(post_save, sender=SDP)
def sdp_post_save(sender, instance, created, **kwargs):
    _send_to_catalogo(_build_payload(instance, created))


@receiver(post_save, sender=Color)
def color_post_save(sender, instance, created, **kwargs):
    _send_to_catalogo(_build_payload(instance, created))
