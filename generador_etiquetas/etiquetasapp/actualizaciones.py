from datetime import timedelta
from zoneinfo import ZoneInfo

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, Exists, F, OuterRef, Q, Value, When
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from .models import GeneracionEtiqueta, InstalacionPTI, LecturaMensajeCatalogo, MensajeActualizacion, Temporada, VersionCatalogoPTI


MODULOS = {"pti": "PTI", "ventana_uva": "Ventana Uva", "ventana_citrico": "Ventana Cítrico"}
MENSAJE_ADMINISTRACION = "administracion"
MODULOS_MENSAJES = {
    **MODULOS, "pti_y_ventana_uva": "PTI y Ventana Uva", MENSAJE_ADMINISTRACION: "Administración",
}

ACCIONES_CATALOGO = {
    "crear": "Se agregó",
    "editar": "Se modificó",
    "eliminar": "Se eliminó",
    "activar": "Se activó",
    "desactivar": "Se desactivó",
}


def revisiones_catalogo(version):
    return {modulo: getattr(version, f"revision_{modulo}") for modulo in MODULOS}


def anio_temporada_activa():
    return Temporada.objects.filter(
        activa=True, anio_inicio__gte=2000, anio_inicio__lte=2100,
        anio_fin=F('anio_inicio') + 1,
    ).values_list("anio_inicio", flat=True).first()


@never_cache
@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def contexto_catalogo(request):
    with transaction.atomic():
        revision = VersionCatalogoPTI.objects.filter(pk=1).values_list("revision", flat=True).first() or 1
        return Response({"revision": revision, "temporada_inicio": anio_temporada_activa()})


def describir_cambio_catalogo(objeto, accion):
    verbo = ACCIONES_CATALOGO[accion]
    if objeto._meta.model_name == "gtin" and objeto.gtin:
        return f"{verbo} {'un nuevo' if accion == 'crear' else 'el'} GTIN {objeto.gtin}."

    catalogo = str(objeto._meta.verbose_name).lower().replace("_", " ").removesuffix(" citrico")
    dato = str(objeto).strip() or str(objeto.pk)
    return f"{verbo} el registro de {catalogo} «{dato}»."


def avisar_generadores(evento, *, using="default"):
    canal = get_channel_layer()
    if canal:
        transaction.on_commit(
            lambda: async_to_sync(canal.group_send)("catalogo", {"type": "broadcast.message", "text": evento}),
            using=using, robust=True,
        )


def marcar_cambio_catalogo(modelo, *, detalle, using="default"):
    nombre = modelo._meta.model_name
    if nombre.endswith("_citrico"):
        modulos = ("ventana_citrico",)
    elif nombre in ("recibidor", "cantidad_cajas"):
        modulos = ("ventana_uva",)
    elif nombre in ("gtin", "color", "variedadimprime_gtin", "variedadvariedadimprime_variedad", "reglacodigobolsa"):
        modulos = ("pti",)
    else:
        modulos = ("pti", "ventana_uva")

    with transaction.atomic(using=using):
        versiones = VersionCatalogoPTI.objects.using(using)
        actual = versiones.filter(pk=1)
        incrementos = {f"revision_{modulo}": F(f"revision_{modulo}") + 1 for modulo in modulos}
        cambios = dict(revision=F("revision") + 1, modificado_en=timezone.now(), **incrementos)
        if not actual.update(**cambios):
            versiones.get_or_create(pk=1)
            actual.update(**cambios)
        version = versiones.get(pk=1)
        if len(modulos) == 1:
            modulo = modulos[0]
            revision = getattr(version, f"revision_{modulo}")
        else:
            modulo = "pti_y_ventana_uva"
            revision = version.revision
        MensajeActualizacion.objects.using(using).create(modulo=modulo, revision=revision, detalle=detalle)
        avisar_generadores({"tipo": "catalogo_actualizado", "revision": version.revision}, using=using)


def mensajes_del_generador(instalacion=None):
    mensajes = MensajeActualizacion.objects.filter(
        instalacion__isnull=True, modulo__in=MODULOS_MENSAJES, retirado_en__isnull=True,
    )
    if instalacion is None:
        return mensajes.annotate(leido=Value(True))
    lecturas = LecturaMensajeCatalogo.objects.filter(instalacion=instalacion, mensaje_id=OuterRef("pk"))
    if instalacion.mensajes_vistos_hasta:
        return mensajes.annotate(leido=Case(
            When(fecha__lte=instalacion.mensajes_vistos_hasta, then=Value(True)), default=Exists(lecturas),
        ))
    return mensajes.annotate(leido=Exists(lecturas))


class HistorialInstalacionSerializer(serializers.Serializer):
    instalacion = serializers.UUIDField(required=False)


def verificar_instalacion(request, instalacion):
    autorizada = getattr(request, 'desktop_installation', None)
    if autorizada is not None and instalacion != autorizada:
        raise PermissionDenied('La credencial pertenece a otra instalación.')


@never_cache
@api_view(["GET"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
def historial_catalogo(request):
    consulta = HistorialInstalacionSerializer(data=request.query_params)
    consulta.is_valid(raise_exception=True)
    id_instalacion = consulta.validated_data.get("instalacion", getattr(request, 'desktop_installation', None))
    verificar_instalacion(request, id_instalacion)
    instalacion = get_object_or_404(InstalacionPTI, pk=id_instalacion) if id_instalacion else None
    mensajes = mensajes_del_generador(instalacion)
    pagina = Paginator(mensajes, 20).get_page(request.query_params.get("pagina"))
    zona = ZoneInfo("America/Santiago")
    entradas = []
    for mensaje in pagina:
        modulo = MODULOS_MENSAJES[mensaje.modulo]
        detalle = mensaje.detalle or f"Cambios publicados en {modulo}."
        if mensaje.modulo == MENSAJE_ADMINISTRACION:
            detalle = "\r\n".join([mensaje.asunto, *detalle.splitlines()])
        entradas.append({
            "id": mensaje.pk,
            "asunto": mensaje.asunto or f"Cambios en {modulo}",
            "cuerpo": mensaje.detalle or detalle,
            "detalle": detalle,
            "modulo": modulo,
            "fecha": timezone.localtime(mensaje.fecha, zona).isoformat(),
            "leido": mensaje.leido,
        })
    return Response({
        "pagina": pagina.number,
        "anterior": pagina.has_previous(),
        "siguiente": pagina.has_next(),
        "sin_leer": mensajes.filter(leido=False).count() if instalacion else 0,
        "mensajes": entradas,
    })


class LecturaMensajeSerializer(serializers.Serializer):
    instalacion = serializers.UUIDField()
    mensaje = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    todos = serializers.BooleanField(required=False, default=False)

    def validate(self, valores):
        if valores['todos'] and 'mensaje' in valores:
            raise serializers.ValidationError({'mensaje': 'Elige un mensaje o marca todos.'})
        if not valores['todos'] and 'mensaje' not in valores:
            raise serializers.ValidationError({'mensaje': 'Indica el mensaje que se ha leído.'})
        return valores


@api_view(["POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@parser_classes([JSONParser])
def marcar_mensaje_leido(request):
    lectura = LecturaMensajeSerializer(data=request.data)
    lectura.is_valid(raise_exception=True)
    verificar_instalacion(request, lectura.validated_data["instalacion"])
    instalacion = get_object_or_404(InstalacionPTI, pk=lectura.validated_data["instalacion"])
    if lectura.validated_data["todos"]:
        hasta = timezone.now()
        InstalacionPTI.objects.filter(pk=instalacion.pk).filter(
            Q(mensajes_vistos_hasta__isnull=True) | Q(mensajes_vistos_hasta__lt=hasta),
        ).update(mensajes_vistos_hasta=hasta)
        instalacion.refresh_from_db(fields=["mensajes_vistos_hasta"])
    else:
        mensaje = get_object_or_404(mensajes_del_generador(), pk=lectura.validated_data["mensaje"])
        LecturaMensajeCatalogo.objects.get_or_create(instalacion=instalacion, mensaje=mensaje)
    return Response({"sin_leer": mensajes_del_generador(instalacion).filter(leido=False).count()})


class GeneracionEtiquetaSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    modulo = serializers.ChoiceField(choices=MODULOS)
    fecha = serializers.DateTimeField()


class ReporteInstalacionSerializer(serializers.Serializer):
    instalacion = serializers.UUIDField()
    equipo = serializers.CharField(max_length=100)
    revision_aplicada = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, allow_null=True, required=False
    )
    revisiones_aplicadas = serializers.DictField(
        child=serializers.IntegerField(min_value=1, max_value=2**63 - 1, allow_null=True), required=False
    )
    en_uso = serializers.BooleanField(required=False)
    inicio_programa = serializers.DateTimeField(required=False)
    mensajes_vistos_hasta = serializers.DateTimeField(required=False)
    generaciones = GeneracionEtiquetaSerializer(many=True, required=False, max_length=100)

    def validate(self, data):
        if "revisiones_aplicadas" in data:
            if set(data["revisiones_aplicadas"]) != set(MODULOS) or "en_uso" not in data:
                raise serializers.ValidationError("Informa los tres módulos y el estado del programa.")
        elif "revision_aplicada" not in data or "generaciones" in data or "inicio_programa" in data:
            raise serializers.ValidationError("Informa las revisiones aplicadas.")
        return data


def _unificar_instalaciones_por_equipo(instalacion_id, equipo_nombre):
    nombre = (equipo_nombre or "").strip()
    if not nombre:
        return
    duplicados = list(InstalacionPTI.objects.filter(equipo__iexact=nombre).exclude(pk=instalacion_id))
    if not duplicados:
        return
    dup_ids = [d.pk for d in duplicados]
    actual = InstalacionPTI.objects.get(pk=instalacion_id)
    primeros = [d.primer_registro for d in [*duplicados, actual] if d.primer_registro is not None]
    conteos = [d.conteo_desde for d in [*duplicados, actual] if d.conteo_desde is not None]
    vistos = [d.mensajes_vistos_hasta for d in [*duplicados, actual] if d.mensajes_vistos_hasta is not None]
    cambios = {}
    if primeros:
        cambios["primer_registro"] = min(primeros)
    if conteos:
        cambios["conteo_desde"] = min(conteos)
    if vistos:
        cambios["mensajes_vistos_hasta"] = max(vistos)
    if cambios:
        InstalacionPTI.objects.filter(pk=instalacion_id).update(**cambios)

    GeneracionEtiqueta.objects.filter(instalacion_id__in=dup_ids).update(instalacion_id=instalacion_id)
    for lectura in LecturaMensajeCatalogo.objects.filter(instalacion_id__in=dup_ids).values_list("mensaje_id", flat=True):
        LecturaMensajeCatalogo.objects.get_or_create(instalacion_id=instalacion_id, mensaje_id=lectura)
    MensajeActualizacion.objects.filter(instalacion_id__in=dup_ids).delete()
    InstalacionPTI.objects.filter(pk__in=dup_ids).delete()


@api_view(["POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@parser_classes([JSONParser])
def estado_instalacion_pti(request):
    reporte = ReporteInstalacionSerializer(data=request.data)
    reporte.is_valid(raise_exception=True)
    valores = reporte.validated_data
    verificar_instalacion(request, valores["instalacion"])
    ahora = timezone.now()
    campos = {"equipo": valores["equipo"], "ultimo_contacto": ahora}
    aplicadas = valores.get("revisiones_aplicadas")
    ingreso = valores.get("inicio_programa")
    if ingreso is not None and ingreso > ahora:
        ingreso = None
    generaciones = valores.get("generaciones")
    mensajes_vistos = valores.get("mensajes_vistos_hasta")
    confirmadas = []
    if aplicadas is not None:
        campos["revisiones_aplicadas"] = aplicadas
        en_uso_hasta = ahora + timedelta(seconds=90) if valores["en_uso"] else None
        if ingreso is None:
            campos["en_uso_hasta"] = en_uso_hasta
    else:
        campos["revision_aplicada"] = valores["revision_aplicada"]

    with transaction.atomic():
        InstalacionPTI.objects.bulk_create(
            [InstalacionPTI(id=valores["instalacion"], primer_registro=ahora, **campos)],
            update_conflicts=True, update_fields=list(campos), unique_fields=["id"],
        )
        if getattr(request, "desktop_installation", None) is None:
            _unificar_instalaciones_por_equipo(valores["instalacion"], valores["equipo"])
        instalacion = InstalacionPTI.objects.filter(pk=valores["instalacion"])
        instalacion.filter(primer_registro__isnull=True).update(primer_registro=ahora)
        if mensajes_vistos is not None:
            instalacion.filter(mensajes_vistos_hasta__isnull=True).update(mensajes_vistos_hasta=min(mensajes_vistos, ahora))
        if ingreso is not None:
            if valores["en_uso"]:
                instalacion.filter(Q(ultimo_ingreso__isnull=True) | Q(ultimo_ingreso__lte=ingreso)).update(
                    ultimo_ingreso=ingreso, en_uso_hasta=en_uso_hasta,
                )
            else:
                # El cierre de una sesión anterior no cambia la presencia de la sesión nueva.
                instalacion.filter(ultimo_ingreso=ingreso).update(en_uso_hasta=None)

        if generaciones is not None:
            ids = [evento["id"] for evento in generaciones]
            GeneracionEtiqueta.objects.bulk_create([
                GeneracionEtiqueta(
                    id=evento["id"], instalacion_id=valores["instalacion"],
                    modulo=evento["modulo"], fecha=min(evento["fecha"], ahora),
                )
                for evento in generaciones
            ], ignore_conflicts=True)
            recibidas = list(GeneracionEtiqueta.objects.filter(
                instalacion_id=valores["instalacion"], pk__in=ids,
            ).values_list("pk", "fecha"))
            confirmadas = [str(pk) for pk, _ in recibidas]
            inicio_conteo = min((fecha for _, fecha in recibidas), default=ahora)
            instalacion.filter(Q(conteo_desde__isnull=True) | Q(conteo_desde__gt=inicio_conteo)).update(
                conteo_desde=inicio_conteo,
            )

        version, _ = VersionCatalogoPTI.objects.get_or_create(pk=1)
        actuales = revisiones_catalogo(version)
        if aplicadas is not None:
            MensajeActualizacion.objects.bulk_create([
                MensajeActualizacion(instalacion_id=valores["instalacion"], modulo=modulo, revision=revision)
                for modulo, revision in aplicadas.items() if revision and revision <= actuales[modulo]
            ], ignore_conflicts=True)
        elif valores["revision_aplicada"] == version.revision:
            # Las versiones anteriores confirmaban un único catálogo completo.
            instalacion.update(revisiones_aplicadas=actuales)

    # Una revisión individual dispararía el aviso de Windows de los ejecutables anteriores.
    respuesta = {
        "revision": version.revision if aplicadas is not None else None,
        "revisiones": actuales, "temporada_inicio": anio_temporada_activa(),
    }
    if generaciones is not None:
        respuesta["generaciones_recibidas"] = confirmadas
    return Response(respuesta)
