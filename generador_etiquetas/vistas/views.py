from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.urls import reverse
from django.db import transaction, models
from django.db.models import Max
from django.db.utils import OperationalError, IntegrityError
from urllib.parse import urlencode
from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import base64
import io
import re
import json

from .borrado_catalogo import responder_borrado
from .catalogos import (
	CATALOG_REGISTRY, _catalogo_queryset, _filas_ordenadas_catalogo, _texto_catalogo,
	filas_catalogo, ordenes_publicados,
)
from .forms import MensajeAdministracionForm
from .models import EtiquetaPTI, EtiquetaVentana, EtiquetaVentanaUva, OrdenCatalogo
from .orden_catalogos import aplicar_orden_catalogo, ordenar_como_voice_pick, ordenar_publicados
from .origen_catalogo import asignar_ubicacion, campo_ubicacion
from etiquetasapp.actualizaciones import (
	MENSAJE_ADMINISTRACION, MODULOS, anio_temporada_activa, avisar_generadores,
	marcar_cambio_catalogo, revisiones_catalogo,
)
from etiquetasapp.codigos_bolsa import resolver_codigo_bolsa
from etiquetasapp.trazabilidad_vicuna import filtrar_catalogo_vicuna, ubicaciones_vicuna
from etiquetasapp.models import (
	Peso, Packing, CategoriaSAG, Productor, Variedad, Lote, VariedadImprime, Color, GTIN, TipoEmbalaje, Calibre, SDP, Recibidor, Cantidad_Cajas,
	VariedadVariedadImprime_variedad, VariedadImprime_GTIN, Trazabilidad
	, variedad_citrico, packing_citrico, calibre_citrico, tipo_embalaje_citrico, recibidor_citrico, productor_citrico, cantidad_cajas_citrico
	, GeneracionEtiqueta, InstalacionPTI, MensajeActualizacion, VersionCatalogoPTI, Temporada
)

from .label_renderers import render_pti_label
from .csharp_pti_renderer import render_pti_csharp, render_ventana_csharp
from .desglose_pti import desglose_pti
from .seleccion_pti import opciones_pti
from .seleccion_ventana import (
	CATALOGOS_VENTANA_CITRICO, impresiones_ventana_uva, origenes_ventana_uva, sdps_ventana_uva,
)


@login_required
def ajax_variedad_imprime(request):
	variedad_id = request.GET.get('variedad_id')
	qs = VariedadImprime.objects.all()
	if variedad_id:
		qs = qs.filter(variedadvariedadimprime_variedad__variedad_id=variedad_id)
	qs = qs.distinct().order_by('dato')
	return JsonResponse({'results': [{'id': o.id, 'text': o.dato} for o in qs]})


@login_required
def ajax_gtin(request):
	variedad_imprime_id = request.GET.get('variedad_imprime_id')
	qs = GTIN.objects.all()
	if variedad_imprime_id:
		# related_name en VariedadImprime_GTIN.gtin = 'variedades_imprime'
		qs = qs.filter(variedades_imprime__variedad_imprime_id=variedad_imprime_id)
	qs = qs.distinct().order_by('gtin')
	return JsonResponse({'results': [{'id': o.id, 'text': o.gtin} for o in qs]})


# -----------------------------
# Admin rápido (modales PTI)
# -----------------------------


def _get_catalog_entry(key: str):
	entry = CATALOG_REGISTRY.get(key.strip()) if isinstance(key, str) else None
	if not entry:
		raise ValueError("Modelo no soportado")
	return entry


def _catalogos_uva(incluir_recibidor=True):
	return [
		{"key": clave, "label": entry["label"]}
		for clave, entry in CATALOG_REGISTRY.items()
		if not clave.endswith("_citrico") and (incluir_recibidor or clave not in ("recibidor", "cantidad_cajas"))
	]


@login_required
def pti_catalog_schema(request):
	key = request.GET.get('model')
	try:
		entry = _get_catalog_entry(key)
	except Exception as e:
		return JsonResponse({"ok": False, "error": str(e)}, status=400)
	model = entry['model']
	has_activo = hasattr(model, 'activo')
	has_peso_fijo = hasattr(model, 'peso_fijo')
	return JsonResponse({
		"model": key,
		"label": entry['label'],
		"display": entry['display'],
		"has_activo": has_activo,
		"has_peso_fijo": has_peso_fijo,
		"fields": entry['fields'] + ([campo_ubicacion(model)] if model in (Packing, Productor, SDP) else []),
	})


@never_cache
@require_GET
def orden_catalogos_sync(request):
	with transaction.atomic():
		return JsonResponse(ordenes_publicados())


@login_required
def pti_catalog_list(request):
	key = request.GET.get('model')
	try:
		entry = _get_catalog_entry(key)
	except Exception as e:
		return JsonResponse({"ok": False, "error": str(e)}, status=400)
	key = key.strip()
	ids = OrdenCatalogo.objects.filter(pk=key).values_list('ids', flat=True).first() if not hasattr(entry['model'], 'orden') else None
	results = [
		{"id": o.id, "text": _texto_catalogo(o, entry['display']), "orden": getattr(o, 'orden', None)}
		for o in _filas_ordenadas_catalogo(key, entry, ids)
	]
	if ids:
		for posicion, item in enumerate(results, start=1):
			item['orden'] = posicion
	return JsonResponse({"results": results})


@login_required
def pti_catalog_get(request):
	key = request.GET.get('model')
	obj_id = request.GET.get('id')
	try:
		entry = _get_catalog_entry(key)
	except Exception as e:
		return JsonResponse({"ok": False, "error": str(e)}, status=400)
	model = entry['model']
	try:
		obj = model.objects.get(pk=obj_id)
	except Exception:
		return JsonResponse({"ok": False, "error": "not_found"}, status=404)
	data = {}
	for f in entry['fields']:
		name = f['name']
		data[name] = getattr(obj, name, "")
	# incluir peso_fijo si existe en el modelo
	if hasattr(obj, 'peso_fijo'):
		data['peso_fijo'] = bool(getattr(obj, 'peso_fijo'))
	if hasattr(obj, 'activo'):
		data['activo'] = bool(obj.activo)
	if model in (Packing, Productor, SDP):
		data['ubicacion_id'] = obj.ubicacion_id
		if obj.ubicacion_id:
			data['ubicacion_texto'] = str(obj.ubicacion)
	return JsonResponse({"obj": data})


def _json_body(request):
	try:
		data = json.loads(request.body.decode('utf-8') or "{}")
	except (ValueError, UnicodeDecodeError):
		return {}
	return data if isinstance(data, dict) else {}


def _gtin_para_barra(gtin):
	if re.fullmatch(r'[0-9]{1,14}', gtin):
		return gtin.zfill(14)
	if re.fullmatch(r'[0-9]{13}K', gtin):
		return gtin
	raise ValidationError('Selecciona un GTIN numérico de hasta 14 dígitos o un código de 13 dígitos terminado en K.')


def _valores_catalogo(entry, data, *, creando=False):
	model = entry['model']
	valores = {}
	for definicion in entry['fields']:
		nombre = definicion['name']
		if not creando and nombre not in data:
			continue
		campo = model._meta.get_field(nombre)
		valor = data.get(nombre, campo.get_default())
		if isinstance(valor, str):
			valor = valor.strip()
		if valor is None or valor == '':
			valor = None if campo.null else ''
		if isinstance(valor, (list, dict, float, bool)):
			raise ValidationError(f"{definicion['label']}: valor inv?lido.")
		try:
			valores[nombre] = campo.clean(valor, None)
		except ValidationError as error:
			raise ValidationError(f"{definicion['label']}: {error.messages[0]}") from error
	if hasattr(model, 'peso_fijo') and 'peso_fijo' in data:
		valores['peso_fijo'] = model._meta.get_field('peso_fijo').clean(data['peso_fijo'], None)
	if model is GTIN and 'gtin' in valores:
		raw_gtin = str(valores.get('gtin') or '').strip()
		if raw_gtin:
			valores['gtin'] = _gtin_para_barra(raw_gtin)
	return valores


def _clave_catalogo(entry, valores):
	model = entry['model']
	if model is VariedadImprime:
		return {campo: valores[campo] for campo in ('var_interno', 'dato')}
	if model is Color:
		return {campo: valores[campo] for campo in ('nombre', 'descripcion')}
	if model is GTIN:
		peso_fijo = valores.get('peso_fijo', False)
		if valores['gtin']:
			return {'gtin': valores['gtin'], 'peso_fijo': peso_fijo}
		if valores['plu']:
			return {'gtin': '', 'plu': valores['plu'], 'peso_fijo': peso_fijo}
		return {}
	campo = entry['display']
	return {campo: valores[campo]} if valores[campo] else {}


def _error_catalogo(mensaje, status):
	return JsonResponse({"ok": False, "message": mensaje}, status=status)


def _crear_catalogo(data, obtener_entry):
	try:
		entry = obtener_entry(data.get('model'))
		valores = _valores_catalogo(entry, data, creando=True)
	except (ValueError, ValidationError) as error:
		return _error_catalogo(error.messages[0] if isinstance(error, ValidationError) else str(error), 400)

	model = entry['model']
	clave = _clave_catalogo(entry, valores)
	try:
		with transaction.atomic():
			existente = model.objects.filter(**clave).first() if clave else None
			if existente:
				return JsonResponse({
					"ok": True, "id": existente.pk, "created": False,
					"message": f"{entry['label']} ya existe",
				})
			asignar_ubicacion(model, data, valores)
			if hasattr(model, 'orden'):
				valores['orden'] = (model.objects.aggregate(Max('orden'))['orden__max'] or 0) + 1
			objeto = model.objects.create(**valores)
	except ValidationError as error:
		return _error_catalogo(error.messages[0], 400)
	except IntegrityError:
		return _error_catalogo(f"{entry['label']} ya existe.", 409)
	return JsonResponse({"ok": True, "id": objeto.pk, "created": True})


def _id_registro(valor):
	texto = str(valor)
	if not re.fullmatch(r'[0-9]{1,19}', texto) or not 1 <= int(texto) <= 2**63 - 1:
		raise ValueError("Identificador inv?lido.")
	return int(texto)


def _actualizar_catalogo(data, obtener_entry):
	try:
		entry = obtener_entry(data.get('model'))
		pk = _id_registro(data.get('id'))
		valores = _valores_catalogo(entry, data)
	except (ValueError, ValidationError) as error:
		return _error_catalogo(error.messages[0] if isinstance(error, ValidationError) else str(error), 400)
	model = entry['model']
	try:
		with transaction.atomic():
			objeto = model.objects.select_for_update().get(pk=pk)
			asignar_ubicacion(model, data, valores, objeto)
			for campo, valor in valores.items():
				setattr(objeto, campo, valor)
			objeto.save(update_fields=valores)
	except model.DoesNotExist:
		return _error_catalogo("El registro ya no est? disponible.", 404)
	except ValidationError as error:
		return _error_catalogo(error.messages[0], 400)
	except IntegrityError:
		if model is GTIN:
			return _error_catalogo('Ya existe este GTIN en la misma modalidad de peso.', 409)
		return _error_catalogo(f"{entry['label']} ya existe.", 409)
	return JsonResponse({"ok": True})


@login_required
@require_POST
def pti_catalog_create(request):
	return _crear_catalogo(_json_body(request), _get_catalog_entry)


@login_required
@require_POST
def pti_catalog_update(request):
	return _actualizar_catalogo(_json_body(request), _get_catalog_entry)


def _estado_catalogo(data, obtener_entry):
	try:
		modelo = obtener_entry(data.get('model'))['model']
		pk = _id_registro(data.get('id'))
	except ValueError as error:
		return _error_catalogo(str(error), 400)
	if not hasattr(modelo, 'activo'):
		return _error_catalogo('Este tipo de dato no se puede activar ni desactivar.', 400)
	with transaction.atomic():
		objeto = modelo.objects.select_for_update().filter(pk=pk).first()
		if objeto is None:
			return _error_catalogo('El registro ya no está disponible.', 404)
		activo = data.get('activo', not objeto.activo)
		if type(activo) is not bool:
			return _error_catalogo('Indica el estado del registro.', 400)
		if objeto.activo != activo:
			objeto.activo = activo
			objeto.save(update_fields=['activo'])
	return JsonResponse({'ok': True, 'activo': activo})


def _borrar_dato(request, obtener_entry):
	consultar = request.method == 'GET'
	data = request.GET if consultar else _json_body(request)
	try:
		modelo = obtener_entry(data.get('model'))['model']
		pk = _id_registro(data.get('id'))
	except ValueError as error:
		return _error_catalogo(str(error), 400)
	return responder_borrado(modelo, pk, consultar, data.get('confirmacion'))


@login_required
@require_POST
def pti_catalog_toggle(request):
	return _estado_catalogo(_json_body(request), _get_catalog_entry)


@login_required
@require_http_methods(['GET', 'POST'])
def pti_catalog_delete(request):
	return _borrar_dato(request, _get_catalog_entry)


@login_required
def pti_catalog_reorder(request):
	if request.method != 'POST':
		return JsonResponse({
			"ok": False,
			"error": "method_not_allowed",
			"message": "Método no permitido. Se requiere POST."
		}, status=405)

	data = _json_body(request)
	model_key = data.get('model')
	if not model_key:
		return JsonResponse({
			"ok": False,
			"error": "missing_model",
			"message": "Se requiere el parámetro 'model'."
		}, status=400)

	try:
		entry = _get_catalog_entry(model_key)
	except Exception as e:
		return JsonResponse({
			"ok": False,
			"error": "invalid_model",
			"message": str(e)
		}, status=400)

	model_key = model_key.strip()
	model = entry['model']
	if model_key.endswith('_citrico'):
		return JsonResponse({
			"ok": False,
			"error": "unsupported",
			"message": f"El modelo '{model_key}' no admite reordenamiento."
		}, status=400)

	raw_ids = data.get('ordered_ids')
	if raw_ids is None:
		raw_ids = data.get('order_ids')
	if raw_ids is None and 'items' in data:
		items = data.get('items')
		if isinstance(items, list):
			raw_ids = [item['id'] if isinstance(item, dict) and 'id' in item else item for item in items]

	if not isinstance(raw_ids, list) or len(raw_ids) == 0:
		return JsonResponse({
			"ok": False,
			"error": "invalid_payload",
			"message": "Se requiere una lista 'ordered_ids' con los IDs en el nuevo orden."
		}, status=400)

	try:
		clean_ids = [int(i) for i in raw_ids]
	except (ValueError, TypeError):
		return JsonResponse({
			"ok": False,
			"error": "invalid_ids",
			"message": "Todos los IDs deben ser números enteros válidos."
		}, status=400)

	if len(clean_ids) != len(set(clean_ids)):
		return JsonResponse({
			"ok": False,
			"error": "duplicate_ids",
			"message": "La lista de IDs no debe contener duplicados."
		}, status=400)

	try:
		with transaction.atomic():
			orden_nativo = hasattr(model, 'orden')
			registros = _catalogo_queryset(entry).select_for_update()
			if orden_nativo:
				id_map = {registro.pk: registro for registro in registros}
				orden_actual = list(id_map)
			else:
				config = OrdenCatalogo.objects.select_for_update().filter(pk=model_key).first()
				base = ordenar_como_voice_pick(model_key, registros, lambda o: _texto_catalogo(o, entry['display']))
				ids_actuales = [registro.pk for registro in base]
				orden_actual = aplicar_orden_catalogo(ids_actuales, config.ids if config else [], lambda pk: pk)

			faltantes = set(clean_ids).difference(orden_actual)
			if faltantes:
				return JsonResponse({
					"ok": False,
					"error": "not_found",
					"message": f"Los siguientes IDs no existen en el catálogo: {sorted(faltantes)}"
				}, status=404)

			enviados = set(clean_ids)
			nuevo_orden = clean_ids + [pk for pk in orden_actual if pk not in enviados]
			if orden_nativo:
				to_update = []
				for index, pk in enumerate(nuevo_orden, start=1):
					obj = id_map[pk]
					if obj.orden != index:
						obj.orden = index
						to_update.append(obj)
				if to_update:
					model.objects.bulk_update(to_update, ['orden'])
					marcar_cambio_catalogo(model, detalle=f"Se cambió el orden del catálogo de {entry['label']}.")
				count = len(to_update)
			else:
				count = sum(antes != despues for antes, despues in zip(orden_actual, nuevo_orden))
				if count:
					OrdenCatalogo.objects.update_or_create(pk=model_key, defaults={'ids': nuevo_orden})
					marcar_cambio_catalogo(model, detalle=f"Se cambió el orden del catálogo de {entry['label']}.")
	except Exception as e:
		return JsonResponse({
			"ok": False,
			"error": "db_error",
			"message": f"Error al persistir el nuevo orden en la base de datos: {str(e)}"
		}, status=500)

	return JsonResponse({
		"ok": True,
		"success": True,
		"message": "Orden actualizado correctamente.",
		"count": count
	})


def _link_config(link_key: str):
	link_key = (link_key or "").strip()
	if link_key == 'variedad_variedadimprime':
		return {
			"model": VariedadVariedadImprime_variedad,
			"left_model": Variedad,
			"right_model": VariedadImprime,
			"left_field": "variedad",
			"right_field": "variedad_imprime",
		}
	if link_key == 'variedadimprime_gtin':
		return {
			"model": VariedadImprime_GTIN,
			"left_model": VariedadImprime,
			"right_model": GTIN,
			"left_field": "variedad_imprime",
			"right_field": "gtin",
		}
	if link_key == 'trazabilidad':
		# Enlaza productor, variedad, lote, variedad_imprime con sdp y color
		return {
			"model": Trazabilidad,
			"left_model": None,  # No aplica, se usan varios campos
			"right_model": None, # No aplica, se usan varios campos
			"left_fields": ["productor", "variedad", "lote", "variedad_imprime"],
			"right_fields": ["sdp", "color"],
		}
	raise ValueError("Link no soportado")


def _get_citrico_entry(key: str):
	"""Like _get_catalog_entry but restrict to keys ending with '_citrico'."""
	entry = CATALOG_REGISTRY.get(key.strip()) if isinstance(key, str) else None
	if not entry or not (str(key or "").strip().endswith("_citrico")):
		raise ValueError("Modelo no soportado para cítricos")
	return entry


@login_required
def pti_catalog_schema_citrico(request):
	key = request.GET.get('model')
	try:
		entry = _get_citrico_entry(key)
	except Exception as e:
		return JsonResponse({"ok": False, "error": str(e)}, status=400)
	model = entry['model']
	has_activo = hasattr(model, 'activo')
	has_peso_fijo = hasattr(model, 'peso_fijo')
	return JsonResponse({
		"model": key,
		"label": entry['label'],
		"display": entry['display'],
		"has_activo": has_activo,
		"has_peso_fijo": has_peso_fijo,
		"fields": entry['fields'],
	})


@login_required
def pti_catalog_list_citrico(request):
	key = request.GET.get('model')
	try:
		entry = _get_citrico_entry(key)
	except Exception as e:
		return JsonResponse({"ok": False, "error": str(e)}, status=400)
	results = [{"id": o.id, "text": _texto_catalogo(o, entry['display'])} for o in filas_catalogo(key.strip())]
	return JsonResponse({"results": results})


@login_required
def pti_catalog_get_citrico(request):
	key = request.GET.get('model')
	obj_id = request.GET.get('id')
	try:
		entry = _get_citrico_entry(key)
	except Exception as e:
		return JsonResponse({"ok": False, "error": str(e)}, status=400)
	model = entry['model']
	try:
		obj = model.objects.get(pk=obj_id)
	except Exception:
		return JsonResponse({"ok": False, "error": "not_found"}, status=404)
	data = {}
	for f in entry['fields']:
		name = f['name']
		data[name] = getattr(obj, name, "")
	# incluir peso_fijo si existe en el modelo
	if hasattr(obj, 'peso_fijo'):
		data['peso_fijo'] = bool(getattr(obj, 'peso_fijo'))
	# incluir peso_fijo si existe en el modelo
	if hasattr(obj, 'peso_fijo'):
		data['peso_fijo'] = bool(getattr(obj, 'peso_fijo'))
	if hasattr(obj, 'activo'):
		data['activo'] = bool(obj.activo)
	return JsonResponse({"obj": data})


@login_required
@require_POST
def pti_catalog_create_citrico(request):
	return _crear_catalogo(_json_body(request), _get_citrico_entry)


@login_required
@require_POST
def pti_catalog_update_citrico(request):
	return _actualizar_catalogo(_json_body(request), _get_citrico_entry)


@login_required
@require_POST
def pti_catalog_toggle_citrico(request):
	return _estado_catalogo(_json_body(request), _get_citrico_entry)


@login_required
@require_http_methods(['GET', 'POST'])
def pti_catalog_delete_citrico(request):
	return _borrar_dato(request, _get_citrico_entry)


@login_required
def pti_traza_options(request):
	"""Opciones base para el modal de trazabilidad."""
	return JsonResponse({
		"productores": [{"id": o.id, "text": str(o)} for o in filas_catalogo('productor') if o.activo],
		"variedades": [{"id": o.id, "text": str(o)} for o in filas_catalogo('variedad')],
		"lotes": [{"id": o.id, "text": str(o)} for o in filas_catalogo('lote')],
		"variedades_imprime": [{"id": o.id, "text": str(o)} for o in filas_catalogo('variedad_imprime')],
		"sdps": [{"id": o.id, "text": str(o)} for o in filas_catalogo('sdp') if o.activo and o.dato.strip()],
		"colores": [_opcion_color(o) for o in filas_catalogo('color') if o.activo],
	})


TRAZABILIDAD_CAMPOS = {
	'productor_id': Productor, 'variedad_id': Variedad, 'lote_id': Lote,
	'variedad_imprime_id': VariedadImprime, 'sdp_id': SDP, 'color_id': Color,
}


def _opcion_color(color):
	return {"id": color.pk, "text": f"{color.nombre} — {color.descripcion}" if color.descripcion else color.nombre}


def _traza_filters(request):
	"""Lee filtros de trazabilidad desde query params."""
	return {
		campo: _id_registro(request.GET[campo])
		for campo in ('productor_id', 'variedad_id', 'lote_id', 'variedad_imprime_id')
		if request.GET.get(campo)
	}


@login_required
def pti_traza_suggest(request):
	"""Sugiere primero los datos enlazados y conserva las opciones para altas nuevas."""
	try:
		filtros = _traza_filters(request)
	except ValueError as error:
		return _error_catalogo(str(error), 400)
	enlaces = filtrar_catalogo_vicuna(Trazabilidad.objects.filter(**filtros))
	sdp_ids = set(enlaces.values_list('sdp_id', flat=True))
	color_ids = set(enlaces.values_list('color_id', flat=True))
	sdps = sorted((o for o in filas_catalogo('sdp') if o.activo and o.dato.strip()),
				  key=lambda sdp: sdp.pk not in sdp_ids)
	colores = sorted((o for o in filas_catalogo('color') if o.activo), key=lambda color: color.pk not in color_ids)

	return JsonResponse({
		"sdps": [{"id": o.id, "text": str(o)} for o in sdps],
		"colores": [_opcion_color(o) for o in colores],
	})


@login_required
def pti_traza_list(request):
	"""Lista enlaces de trazabilidad para la combinación seleccionada."""
	try:
		filtros = _traza_filters(request)
	except ValueError as error:
		return _error_catalogo(str(error), 400)
	ubicaciones = ubicaciones_vicuna()
	qs = Trazabilidad.objects.filter(
		**filtros, productor__ubicacion_id__in=ubicaciones, sdp__ubicacion_id__in=ubicaciones,
	).select_related('productor', 'variedad', 'lote', 'variedad_imprime', 'sdp', 'color')
	qs = qs.order_by('-actualizado_en', '-creado_en')[:200]

	results = []
	for row in qs:
		left_txt = " | ".join([
			str(row.productor),
			str(row.variedad),
			str(row.lote),
			f"{row.variedad_imprime.var_interno} {row.variedad_imprime.dato}".strip(),
		])
		right_txt = f"{row.sdp} | {row.color if row.color else '(Sin color)'}"
		results.append({
			"id": row.id,
			"left_text": left_txt,
			"right_text": right_txt,
		})
	return JsonResponse({"results": results})


@login_required
@require_POST
def pti_traza_add(request):
	data = _json_body(request)
	try:
		ids = {campo: _id_registro(data.get(campo)) for campo in TRAZABILIDAD_CAMPOS}
	except ValueError:
		return _error_catalogo("Selecciona todos los datos de trazabilidad, incluido el color.", 400)
	try:
		with transaction.atomic():
			ubicaciones = ubicaciones_vicuna()
			for campo, modelo in TRAZABILIDAD_CAMPOS.items():
				opciones = modelo.objects.filter(pk=ids[campo], activo=True)
				if modelo in (Productor, SDP):
					opciones = opciones.filter(ubicacion_id__in=ubicaciones)
				if not opciones.exists():
					return _error_catalogo("Selecciona datos activos del catálogo de Vicuña.", 400)
			obj, created = Trazabilidad.objects.get_or_create(**ids)
	except IntegrityError:
		return _error_catalogo("Los datos cambiaron. Vuelve a cargar las opciones de trazabilidad.", 409)
	return JsonResponse({"ok": True, "created": created, "id": obj.id})


@login_required
@require_POST
def pti_traza_delete(request):
	data = _json_body(request)
	try:
		row_id = _id_registro(data.get('id'))
	except ValueError as error:
		return _error_catalogo(str(error), 400)
	if not Trazabilidad.objects.filter(pk=row_id).delete()[0]:
		return JsonResponse({"ok": False, "error": "not_found"}, status=404)
	return JsonResponse({"ok": True})


@login_required
def pti_link_options(request):
	link = request.GET.get('link')
	side = request.GET.get('side')
	cfg = _link_config(link)
	if cfg.get('left_fields'):
		clave = request.GET.get('field')
		if clave not in cfg['left_fields'] + cfg['right_fields']:
			return JsonResponse({'results': []})
	else:
		modelo = cfg['left_model'] if side == 'left' else cfg['right_model']
		clave = next(clave for clave, entrada in CATALOG_REGISTRY.items() if entrada['model'] is modelo)
	campo = CATALOG_REGISTRY[clave]['display']
	results = [{"id": o.id, "text": _texto_catalogo(o, campo)} for o in filas_catalogo(clave)]
	return JsonResponse({"results": results})


@login_required
def pti_link_list(request):
	link = request.GET.get('link')
	left_id = request.GET.get('left_id')
	cfg = _link_config(link)
	# Si la configuración define campos compuestos (ej. trazabilidad), delegar
	if cfg.get('left_fields'):
		return pti_traza_list(request)
	M = cfg['model']
	lf = cfg['left_field']
	qs = M.objects.all()
	if left_id:
		qs = qs.filter(**{f"{lf}_id": left_id})
	results = []
	for row in qs:
		lobj = getattr(row, lf)
		robj = getattr(row, cfg['right_field'])
		ltxt = str(lobj)
		if isinstance(lobj, VariedadImprime):
			ltxt = f"{lobj.var_interno} {lobj.dato}".strip()
		rtxt = _texto_catalogo(robj, 'gtin') if isinstance(robj, GTIN) else str(robj)
		results.append({
			"id": row.id,
			"left_text": ltxt,
			"right_text": rtxt,
		})
	return JsonResponse({"results": results})


@login_required
def pti_link_add(request):
	data = _json_body(request)
	cfg = _link_config(data.get('link'))
	# Delegar a trazabilidad si la configuración usa campos compuestos
	if cfg.get('left_fields'):
		return pti_traza_add(request)
	M = cfg['model']
	lf = cfg['left_field']
	rf = cfg['right_field']
	obj, created = M.objects.get_or_create(
		**{f"{lf}_id": data.get('left_id'), f"{rf}_id": data.get('right_id')}
	)
	return JsonResponse({"ok": True, "created": created, "id": obj.id})


@login_required
@require_http_methods(['GET', 'POST'])
def pti_link_delete(request):
	consultar = request.method == 'GET'
	data = request.GET if consultar else _json_body(request)
	if not isinstance(data.get('link'), str):
		return _error_catalogo('Indica el tipo de enlace.', 400)
	try:
		config = _link_config(data['link'])
		link_id = _id_registro(data.get('id'))
	except ValueError as error:
		return _error_catalogo(str(error), 400)
	return responder_borrado(config['model'], link_id, consultar, data.get('confirmacion'), exigir_confirmacion=False)


# Vista Login
class LoginView(View):
	def get(self, request):
		return render(request, 'vistas/login.html')

	def post(self, request):
		username = request.POST.get('username')
		password = request.POST.get('password')
		user = authenticate(request, username=username, password=password)
		if user is not None:
			auth_login(request, user)
			return redirect('menu_principal')
		else:
			messages.error(request, 'Usuario o contraseña incorrectos')
			return render(request, 'vistas/login.html')


@login_required
def logout_view(request):
	auth_logout(request)
	return redirect('login')


def _safe_get(model, pk):
	if not pk:
		return None
	try:
		return model.objects.get(pk=pk)
	except Exception:
		return None


def _pack_date_strings(fecha_agricola: str) -> tuple[str, str]:
	"""Convierte el período y día agrícolas con la temporada usada en el escritorio."""
	if not re.fullmatch(r'[0-9]{4}', fecha_agricola):
		return 'ERROR', 'ERROR'
	periodo, dia = int(fecha_agricola[:2]), int(fecha_agricola[2:])
	if not 1 <= periodo <= 7:
		return 'ERROR', 'ERROR'
	anio_inicio = anio_temporada_activa()
	if anio_inicio is None:
		return 'ERROR', 'ERROR'
	anio, mes = (anio_inicio, periodo + 10) if periodo <= 2 else (anio_inicio + 1, periodo - 2)
	try:
		fecha = date(anio, mes, dia)
	except ValueError:
		return 'ERROR', 'ERROR'
	meses = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
	return f'{meses[mes - 1]} {dia:02d}', fecha.strftime('%y%m%d')


def _voice_pick(gtin: str, lot: str) -> str:
	# Mismo CRC16 y concatenación que VoiceCodesinFecha del escritorio.
	crc = 0
	for valor in (gtin + lot).encode('ascii', errors='replace'):
		crc ^= valor
		for _ in range(8):
			crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
	return f'{crc % 10000:04d}'


def _codigo_bolsa_pti(codigo, gtin, plu):
	if codigo and codigo.strip('0'):
		return codigo
	for valor in (gtin, plu):
		if len(valor) == 13:
			return valor[2:]
		if len(valor) == 12:
			return valor
	return '0000000000000'


_CAMPOS_VISTA_PREVIA_PTI = (
	('peso', 'Peso'), ('productor', 'Productor'), ('gtin', 'GTIN'),
	('packing', 'Packing'), ('variedad', 'Variedad'), ('tipo_embalaje', 'Tipo Embalaje'),
	('cat_sag', 'CAT (SAG)'), ('lote', 'Lote'), ('calibre_sag', 'Calibre (SAG)'),
	('fecha_agricola', 'Fecha Agri.'), ('variedad_imprime', 'Variedad Imprime'), ('sdp', 'SdP'),
	('linea', 'Línea'), ('color', 'Color'),
)


@login_required
def pti_preview_png(request):
	"""Genera un PNG (preview) de la etiqueta PTI usando coordenadas oficiales C# o fallback PIL."""
	catalogo = request.GET.get('catalogo') == '1'
	con_desglose = catalogo and request.GET.get('desglose') == '1'
	simulacion = not catalogo and request.GET.get('simulacion') == '1'
	if catalogo:
		seleccion = opciones_pti(request.GET)['seleccion']
		if any(pk is None or str(pk) != request.GET.get(campo) for campo, pk in seleccion.items()):
			return HttpResponse('Completa los datos de una combinación disponible.', status=400)

	fecha_agricola_raw = request.GET.get('fecha_agricola')
	linea_raw = request.GET.get('linea')
	if catalogo or fecha_agricola_raw is not None or linea_raw is not None:
		fecha_agricola_val = (fecha_agricola_raw or "").strip()
		linea_val = (linea_raw or "").strip()
		if not re.fullmatch(r'^[0-9]{4}$', fecha_agricola_val):
			return HttpResponse("La fecha agrícola debe tener exactamente 4 dígitos.", status=400)
		if not re.fullmatch(r'^[A-Za-z0-9]{2}$', linea_val):
			return HttpResponse("La línea debe tener exactamente 2 caracteres.", status=400)

	# IDs o búsqueda por modelo
	peso = _safe_get(Peso, request.GET.get('peso'))
	packing = _safe_get(Packing, request.GET.get('packing'))
	productor = _safe_get(Productor, request.GET.get('productor'))
	variedad = _safe_get(Variedad, request.GET.get('variedad'))
	variedad_imprime = _safe_get(VariedadImprime, request.GET.get('variedad_imprime'))
	color = _safe_get(Color, request.GET.get('color'))
	gtin_obj = _safe_get(GTIN, request.GET.get('gtin'))
	tipo_embalaje = _safe_get(TipoEmbalaje, request.GET.get('tipo_embalaje'))
	calibre = _safe_get(Calibre, request.GET.get('calibre_sag'))
	if catalogo and calibre and calibre.solo_ventana_uva:
		return HttpResponse('Selecciona un calibre del catálogo PTI.', status=400)
	sdp = None if simulacion else _safe_get(SDP, request.GET.get('sdp'))
	lote_obj = None if simulacion else _safe_get(Lote, request.GET.get('lote'))
	cat = _safe_get(CategoriaSAG, request.GET.get('cat_sag'))

	# Respaldo para cadenas directas si _safe_get no encuentra por PK
	raw_gtin_param = (request.GET.get('gtin') or "").strip()
	if not gtin_obj and raw_gtin_param:
		gtin_obj = GTIN.objects.filter(gtin=raw_gtin_param).first()

	raw_lote_param = (request.GET.get('lote') or "").strip()
	if not lote_obj and raw_lote_param:
		try:
			lote_obj = Lote.objects.filter(dato=raw_lote_param).first() or Lote.objects.filter(dato__icontains=raw_lote_param).first()
		except Exception:
			lote_obj = None

	raw_var_imp_param = (request.GET.get('variedad_imprime') or "").strip()
	if not variedad_imprime and raw_var_imp_param:
		try:
			variedad_imprime = VariedadImprime.objects.filter(dato__iexact=raw_var_imp_param).first() or VariedadImprime.objects.filter(dato__icontains=raw_var_imp_param).first()
		except Exception:
			variedad_imprime = None

	raw_variedad_param = (request.GET.get('variedad') or "").strip()
	if not variedad and raw_variedad_param:
		try:
			nombre = raw_variedad_param.upper()
			variedad = Variedad.objects.filter(dato=nombre).first() or Variedad.objects.filter(dato__contains=nombre).first()
		except Exception:
			variedad = None

	fecha_agricola = (request.GET.get('fecha_agricola') or "").strip()
	linea = (request.GET.get('linea') or "").strip()

	pack_date, yymmdd = _pack_date_strings(fecha_agricola)

	gtin_original = (getattr(gtin_obj, 'gtin', '') or raw_gtin_param or '').strip()
	try:
		gtin = _gtin_para_barra(gtin_original) if gtin_original else ''
	except ValidationError as error:
		return HttpResponse(error.messages[0], status=400)
	es_gs1 = not gtin_original.endswith('K')
	extra = {} if catalogo else request.GET
	plu = (getattr(gtin_obj, 'plu', '') or extra.get('plu', '')).strip()
	cod_bolsa = (getattr(gtin_obj, 'cod_bolsa', '') or extra.get('cod_bolsa', '')).strip()

	csg = (getattr(productor, 'CSG', '') or '').strip() if productor else ""
	var_interno = (getattr(variedad_imprime, 'var_interno', '') or '').strip()
	lot_txt = (getattr(lote_obj, 'dato', '') or raw_lote_param or '').strip()
	lot = f"{csg}{var_interno}{lot_txt}" if (csg or var_interno or lot_txt) else ""

	ubic = getattr(packing, 'ubicacion', None)
	location = ', '.join(valor for valor in (getattr(ubic, campo, '') for campo in ('region', 'provincia', 'comuna')) if valor)
	ggn_registrado = getattr(ubic, 'ggn', '')
	gln_registrado = getattr(ubic, 'gln', '')
	ggn = f'GGN: {ggn_registrado}' if ggn_registrado else ''
	gln = f'GLN: {gln_registrado}' if gln_registrado else ''
	if packing is None:
		location = (request.GET.get('location') or request.GET.get('ubicacion') or location).strip()
		ggn = (request.GET.get('ggn') or ggn).strip()
		gln = (request.GET.get('gln') or gln).strip()

	cod_bolsa_registrado, plu_registrado = cod_bolsa, plu
	origen_bolsa = ''
	if catalogo:
		cod_bolsa, origen_bolsa = resolver_codigo_bolsa(gtin_obj, tipo_embalaje, variedad_imprime)
	else:
		cod_bolsa = _codigo_bolsa_pti(cod_bolsa, gtin, plu)
	nombre_impresion = getattr(variedad_imprime, 'dato', '') or raw_var_imp_param
	nombre_impresion = re.sub(r'^\s*\d+\s*[-_.:]?\s*', '', nombre_impresion).replace('_', ' ')
	plu = plu or cod_bolsa[-5:]
	titulo_plu = '' if request.GET.get('es_peso_fijo') == '1' else f'PLU #{plu}'

	data = {
		'gtin': gtin,
		'es_gs1': es_gs1,
		'fecha_agricola': fecha_agricola,
		'fecha_yymmdd': yymmdd,
		'pack_date': pack_date,
		'lote': lot_txt,
		'linea': linea,
		'lot': lot,
		'csg': csg,
		'csp': str(getattr(packing, 'csp', '') or extra.get('csp') or ''),
		'sdp': getattr(sdp, 'dato', '') if sdp else (request.GET.get('sdp') or '').strip(),
		'calibre': getattr(calibre, 'dato', '') if calibre else (request.GET.get('calibre_sag') or '').strip(),
		'tipo_embalaje': getattr(tipo_embalaje, 'dato', '') if tipo_embalaje else (request.GET.get('tipo_embalaje') or '').strip(),
		'peso': getattr(peso, 'dato', '') if peso else (request.GET.get('peso') or '').strip(),
		'especie': (getattr(color, 'nombre', '') or getattr(variedad, 'dato', '') or request.GET.get('especie') or request.GET.get('variedad') or '').strip(),
		'variedad_imprime': nombre_impresion,
		'location': location,
		'ggn': ggn,
		'gln': gln,
		'plu': plu,
		'titulo_plu': titulo_plu,
		'cod_bolsa': cod_bolsa,
		'cat': getattr(cat, 'nombre', '') if cat else 'Cat 1 / US #1',
	}
	data['voice_pick'] = _voice_pick(gtin_original, lot)
	if catalogo:
		data['fecha_lote'] = f'{fecha_agricola} / {lot_txt}{linea}'
		data['origen_bolsa'] = origen_bolsa
		data['omitir_codigo_bolsa'] = bool(getattr(tipo_embalaje, 'omitir_codigo_bolsa', False)) or origen_bolsa in ('granel', 'sin_codigo_bolsa', 'faltante')

	# Intento 1: Renderizado oficial C# (1280 x 1040 a 406 DPI, 80 x 65 mm en papel)
	png_bytes = render_pti_csharp(data)

	# Intento 2 (Fallback): Renderizado en Python PIL si C# no está disponible o falla
	if not png_bytes:
		if not es_gs1 or con_desglose or request.GET.get('requiere_motor') == '1':
			return HttpResponse('El motor de etiquetas no está disponible. Intenta nuevamente.', status=503)
		img = render_pti_label(data)
		buf = io.BytesIO()
		img.save(buf, format='PNG')
		png_bytes = buf.getvalue()

	if con_desglose:
		data.update({
			'productor': getattr(productor, 'dato', ''),
			'variedad_cosechada': getattr(variedad, 'dato', ''),
			'packing': getattr(packing, 'dato', ''),
			'codigo_sector': getattr(packing, 'codigo_sector', ''),
			'var_interno': var_interno,
			'cod_bolsa_registrado': cod_bolsa_registrado,
			'plu_registrado': plu_registrado,
			'origen_ubicacion': (
				'La etiqueta usa la ubicación del packing para las tres filas.'
				if all(getattr(ubic, campo, '') for campo in ('region', 'provincia', 'comuna'))
				else 'Completa la ubicación del packing en el catálogo.'
			),
			'origen_ggn': 'Número GlobalG.A.P. del packing.' if ggn_registrado else 'Completa el GGN del packing en el catálogo.',
			'origen_gln': 'Número global de localización del packing.' if gln_registrado else 'Completa el GLN del packing en el catálogo.',
		})
		return JsonResponse({
			'imagen': base64.b64encode(png_bytes).decode('ascii'),
			'zonas': desglose_pti(data),
		}, headers={'Cache-Control': 'no-store'})

	response = HttpResponse(png_bytes, content_type='image/png')
	if catalogo:
		response['Cache-Control'] = 'no-store'
		response['X-PTI-Origen-Bolsa'] = origen_bolsa
		if cod_bolsa:
			response['X-PTI-Codigo-Bolsa'] = cod_bolsa
		if yymmdd == 'ERROR':
			response['X-PTI-Advertencia'] = 'fecha_invalida'
		elif packing is not None and not (packing.csp and packing.csp > 0):
			response['X-PTI-Advertencia'] = 'csp_faltante'
		elif not all(str(getattr(ubic, campo, '') or '').strip() for campo in ('region', 'provincia', 'comuna', 'ggn', 'gln')):
			response['X-PTI-Advertencia'] = 'origen_incompleto'
	return response


def _respuesta_ventana_png(data, *, citrico=False):
	png = render_ventana_csharp(data, citrico=citrico)
	if png is None:
		return HttpResponse('No se pudo generar la etiqueta. El motor C# de Ventana no está disponible.', status=503)
	return HttpResponse(png, content_type='image/png')


@login_required
def ventana_uva_preview_png(request):
	"""Prepara los datos de Ventana Uva para el motor C#."""
	fecha_agricola = (request.GET.get('fecha_agricola') or "").strip()
	linea = (request.GET.get('linea') or "").strip()

	if not re.fullmatch(r'^[0-9]{4}$', fecha_agricola):
		return HttpResponse("La fecha agrícola debe tener exactamente 4 dígitos.", status=400)
	if not re.fullmatch(r'^[A-Za-z0-9]{2}$', linea):
		return HttpResponse("La línea debe tener exactamente 2 caracteres.", status=400)

	recibidor = _safe_get(Recibidor, request.GET.get('recibidor'))
	packing = _safe_get(Packing, request.GET.get('packing'))
	productor = _safe_get(Productor, request.GET.get('productor'))
	tipo_embalaje = _safe_get(TipoEmbalaje, request.GET.get('tipo_embalaje'))
	calibre = _safe_get(Calibre, request.GET.get('calibre_sag'))
	lote_obj = _safe_get(Lote, request.GET.get('lote'))
	cc = _safe_get(Cantidad_Cajas, request.GET.get('cantidad_cajas'))
	if request.GET.get('catalogo') == '1':
		peso_fijo = request.GET.get('es_peso_fijo') == '1'
		if not tipo_embalaje or not tipo_embalaje.activo or tipo_embalaje.peso_fijo != peso_fijo:
			return HttpResponse('Selecciona un tipo de embalaje activo para la modalidad de peso elegida.', status=400)
		if not cc or not cc.activo:
			return HttpResponse('Selecciona una cantidad de cajas disponible.', status=400)
	variedad_imprime = None
	sdp = None
	campos_origen = ('productor', 'variedad', 'lote', 'lote_txt', 'variedad_imprime', 'sdp')
	if request.GET.get('catalogo') == '1' or any(request.GET.get(campo) for campo in campos_origen):
		if not request.GET.get('lote') and request.GET.get('lote_txt', '').strip():
			lote_obj = Lote.objects.filter(dato=request.GET['lote_txt'].strip()).first()
		if productor is None or lote_obj is None:
			return HttpResponse('Selecciona el productor y el lote en la vista previa.', status=400)

		vicuna = ubicaciones_vicuna()
		origen = origenes_ventana_uva(vicuna).filter(productor=productor, lote=lote_obj)
		impresion_pk = request.GET.get('variedad_imprime')
		variedad_imprime = _safe_get(VariedadImprime, impresion_pk)
		if impresion_pk and variedad_imprime is None:
			return HttpResponse('Selecciona una Variedad Imprime disponible para este origen.', status=400)
		variedad_pk = request.GET.get('variedad')
		if variedad_pk:
			variedad = _safe_get(Variedad, variedad_pk)
			origen = origen.filter(variedad=variedad)
			variedad_id = getattr(variedad, 'pk', None)
		else:
			# Las primeras vistas enviaban el lote y Variedad Imprime, sin la variedad de campo.
			coincidencias = origen.filter(variedad_imprime=variedad_imprime) if variedad_imprime else origen
			variedades = list(coincidencias.order_by('variedad_id').values_list('variedad_id', flat=True).distinct()[:2])
			if len(variedades) != 1:
				return HttpResponse('Selecciona la variedad de campo en la vista previa.', status=400)
			variedad_id = variedades[0]
			origen = origen.filter(variedad_id=variedad_id)
		if not origen.exists():
			return HttpResponse('El lote seleccionado no está enlazado a ese productor y variedad en Vicuña.', status=400)

		impresiones = impresiones_ventana_uva(origen)
		sdp_pk = request.GET.get('sdp')
		ordenes = ordenes_publicados('variedad_imprime', 'sdp') if not variedad_imprime or not sdp_pk else {}
		if variedad_imprime:
			variedad_imprime = impresiones.filter(pk=variedad_imprime.pk).first()
		else:
			variedad_imprime = next(iter(ordenar_publicados(
				impresiones, ordenes, 'variedad_imprime', 'uva', variedad_id, clave=lambda registro: registro.pk,
			)), None)
		if variedad_imprime is None:
			return HttpResponse('Selecciona una Variedad Imprime disponible para este origen.', status=400)

		sdps = sdps_ventana_uva(origen, vicuna)
		if sdp_pk:
			sdp = next((registro for registro in sdps if str(registro.pk) == sdp_pk), None)
			if sdp is None:
				return HttpResponse('El SdP seleccionado no corresponde al productor, la variedad y el lote.', status=400)
		else:
			sdp = next(iter(ordenar_publicados(
				sdps, ordenes, 'sdp', productor.pk, variedad_id, lote_obj.pk, clave=lambda registro: registro.pk,
			)), None)

	def _loc_origen(obj):
		u = getattr(obj, 'ubicacion', None)
		return ', '.join(
			valor.strip().upper() for valor in (getattr(u, 'provincia', ''), getattr(u, 'comuna', ''))
			if valor and valor.strip()
		)

	csg = (getattr(productor, 'CSG', '') or '').strip()
	data = {
		'recibidor': getattr(recibidor, 'dato', '') if recibidor else '',
		'variedad_imprime': getattr(variedad_imprime, 'dato', '') if variedad_imprime else '',
		'variedad_codigo': getattr(variedad_imprime, 'var_interno', ''),
		'tipo_embalaje': getattr(tipo_embalaje, 'dato', '') if tipo_embalaje else '',
		'calibre': getattr(calibre, 'dato', '') if calibre else '',
		'cantidad_cajas': str(getattr(cc, 'cantidad', '') or ''),
		'fecha_agricola': fecha_agricola,
		'lote': getattr(lote_obj, 'dato', ''),
		'linea': linea,
		'csg': csg,
		'csp': str(getattr(packing, 'csp', '') or ''),
		'sdp': getattr(sdp, 'dato', '').strip(),
		'location_packing': _loc_origen(packing),
		'location_productor': _loc_origen(productor),
		'location_sdp': _loc_origen(sdp),
	}
	return _respuesta_ventana_png(data)


@login_required
def ventana_preview_png(request, citrico=False):
	"""Selecciona el renderizador según el módulo de la ruta."""
	if not citrico:
		return ventana_uva_preview_png(request)
	fecha_agricola = (request.GET.get('fecha_agricola') or "").strip()
	linea = (request.GET.get('linea') or "").strip()

	if not re.fullmatch(r'^[0-9]{4}$', fecha_agricola):
		return HttpResponse("La fecha agrícola debe tener exactamente 4 dígitos.", status=400)
	if not re.fullmatch(r'^[A-Za-z0-9]{2}$', linea):
		return HttpResponse("La línea debe tener exactamente 2 caracteres.", status=400)

	seleccion = {}
	for campo, etiqueta, modelo, _ in CATALOGOS_VENTANA_CITRICO:
		pk = request.GET.get(campo)
		registro = _safe_get(modelo, pk)
		if pk and (registro is None or not registro.activo):
			return HttpResponse(
				f'El dato seleccionado en {etiqueta} ya no está disponible. Vuelve a abrir la vista previa y elige otro.',
				status=400,
			)
		seleccion[campo] = registro

	csg = (getattr(seleccion['productor'], 'CSG', '') or '').strip()
	if not csg:
		return HttpResponse(
			'Selecciona un productor de Cítrico con CSG registrado. Puedes completar el CSG en Datos de origen.',
			status=400,
		)
	csp = getattr(seleccion['packing'], 'csp', None)
	if csp is None or csp <= 0:
		return HttpResponse(
			'Selecciona un packing de Cítrico con CSP registrado. Puedes completar el CSP en Datos de origen.',
			status=400,
		)

	lote_txt = (request.GET.get('lote_txt') or "").strip()

	data = {
		'recibidor': getattr(seleccion['recibidor'], 'recibidor', ''),
		'tipo_embalaje': getattr(seleccion['tipo_embalaje'], 'tipo_embalaje', ''),
		'calibre': getattr(seleccion['calibre_sag'], 'dato', ''),
		'cantidad_cajas': str(getattr(seleccion['cantidad_cajas'], 'cantidad_cajas', '') or ''),
		'fecha_agricola': fecha_agricola,
		'lote': lote_txt,
		'csg': csg,
		'csp': str(csp),
		'numero_interno': getattr(seleccion['variedad'], 'numero_interno', ''),
	}
	return _respuesta_ventana_png(data, citrico=True)


# Vista Menú Principal
@method_decorator(login_required, name='dispatch')
class MenuPrincipalView(View):
	def get(self, request):
		return render(request, 'vistas/menu_principal.html')


@staff_member_required(login_url='login')
@never_cache
def actualizaciones_pti(request):
	version = VersionCatalogoPTI.objects.filter(pk=1).first() or VersionCatalogoPTI()
	actuales = revisiones_catalogo(version)
	modulos = {
		clave: {'clave': clave, 'nombre': nombre, 'revision': actuales[clave],
			'actualizados': 0, 'pendientes': 0, 'pendientes_en_uso': 0, 'etiquetas_hoy': 0}
		for clave, nombre in MODULOS.items()
	}
	instalaciones_por_nombre = {}
	for instalacion in InstalacionPTI.objects.order_by('-ultimo_contacto', 'id'):
		nombre = instalacion.equipo.strip().casefold()
		instalaciones_por_nombre.setdefault(nombre or instalacion.pk, []).append(instalacion)
	ahora = timezone.now()
	inicio_hoy = timezone.localtime(ahora, ZoneInfo('America/Santiago')).replace(
		hour=0, minute=0, second=0, microsecond=0,
	)
	generaciones = {
		(fila['instalacion_id'], fila['modulo']): fila
		for fila in GeneracionEtiqueta.objects.values('instalacion_id', 'modulo').annotate(
			total=models.Count('pk'),
			hoy=models.Count('pk', filter=models.Q(fecha__gte=inicio_hoy)),
			ultima=Max('fecha'),
		)
	}
	equipos = []
	for instalaciones in instalaciones_por_nombre.values():
		reciente = instalaciones[0]
		activas = [instalacion for instalacion in instalaciones
			if instalacion.en_uso_hasta and instalacion.en_uso_hasta > ahora]
		equipo = SimpleNamespace(
			equipo=reciente.equipo.strip(),
			primer_registro=min((i.primer_registro for i in instalaciones if i.primer_registro), default=None),
			ultimo_ingreso=max((i.ultimo_ingreso for i in instalaciones if i.ultimo_ingreso), default=None),
			ultimo_contacto=reciente.ultimo_contacto,
			conteo_desde=min((i.conteo_desde for i in instalaciones if i.conteo_desde), default=None),
			en_uso=bool(activas),
			estado_modulos=[],
			ultima_etiqueta=None,
			etiquetas_total=0,
			etiquetas_hoy=0,
		)

		# Una instalación antigua sin conexión no debe dejar pendiente a la que se está usando.
		instalaciones_visibles = activas or [reciente]
		for clave, modulo in modulos.items():
			revision = modulo['revision']
			aplicadas = (i.revisiones_aplicadas.get(clave) for i in instalaciones_visibles)
			aplicada = next((valor for valor in aplicadas if valor != revision), revision)
			actualizado = aplicada == revision

			conteos = [generaciones.get((i.pk, clave), {}) for i in instalaciones]
			etiquetas_hoy = sum(conteo.get('hoy', 0) for conteo in conteos)
			etiquetas_total = sum(conteo.get('total', 0) for conteo in conteos)
			equipo.estado_modulos.append({
				'actualizado': actualizado, 'revision': aplicada,
				'etiquetas_hoy': etiquetas_hoy, 'etiquetas_total': etiquetas_total,
			})
			ultima = max((conteo['ultima'] for conteo in conteos if conteo.get('ultima')), default=None)
			if ultima is not None and (equipo.ultima_etiqueta is None or ultima > equipo.ultima_etiqueta):
				equipo.ultima_etiqueta = ultima
			equipo.etiquetas_hoy += etiquetas_hoy
			equipo.etiquetas_total += etiquetas_total
			modulo['etiquetas_hoy'] += etiquetas_hoy
			modulo['actualizados' if actualizado else 'pendientes'] += 1
			if equipo.en_uso and not actualizado:
				modulo['pendientes_en_uso'] += 1
		if equipo.en_uso:
			fechas = [fecha for fecha in (equipo.ultimo_ingreso, equipo.ultima_etiqueta) if fecha]
			equipo.inactivo_desde = max(fechas, default=None) if equipo.conteo_desde else None
		else:
			equipo.inactivo_desde = equipo.ultimo_contacto
		equipos.append(equipo)
	equipos.sort(key=lambda equipo: equipo.equipo.casefold())
	plantilla = ('vistas/actualizaciones_contenido.html' if request.GET.get('fragmento') == '1'
		else 'vistas/actualizaciones_pti.html')
	return render(request, plantilla, {
		'modulos': list(modulos.values()),
		'equipos': equipos,
		'ahora': ahora,
		'en_uso': sum(equipo.en_uso for equipo in equipos),
		'mensajes': [
			{'modulo': MODULOS[m.modulo], 'revision': m.revision, 'fecha': m.fecha,
				'equipo': m.instalacion.equipo}
			for m in MensajeActualizacion.objects.filter(
				modulo__in=MODULOS, instalacion__isnull=False,
			).select_related('instalacion')[:30]
		],
	})


# Mensajes publicados por Administración.
@staff_member_required(login_url='login')
@never_cache
@require_http_methods(['GET', 'POST'])
def mensajes_administracion(request):
	formulario = MensajeAdministracionForm(request.POST if request.method == 'POST' else None)
	if request.method == 'POST' and formulario.is_valid():
		datos = formulario.cleaned_data
		_, creado = MensajeActualizacion.objects.get_or_create(
			publicacion=datos['publicacion'],
			defaults={
				'modulo': MENSAJE_ADMINISTRACION, 'asunto': datos['asunto'],
				'detalle': datos['mensaje'], 'autor': request.user,
			},
		)
		if creado:
			avisar_generadores({'tipo': 'mensajes_actualizados'})
		messages.success(request, 'Mensaje publicado.' if creado else 'Este mensaje ya se publicó.')
		return redirect('mensajes_administracion')

	publicados = MensajeActualizacion.objects.filter(
		modulo=MENSAJE_ADMINISTRACION,
		retirado_en__isnull=True
	).select_related('autor')
	retirados = MensajeActualizacion.objects.filter(
		modulo=MENSAJE_ADMINISTRACION,
		retirado_en__isnull=False
	).select_related('autor').order_by('-retirado_en')
	return render(request, 'vistas/mensajes_administracion.html', {
		'formulario': formulario,
		'publicados': Paginator(publicados, 12).get_page(request.GET.get('pagina')),
		'retirados': retirados,
	})


@staff_member_required(login_url='login')
@require_POST
def retirar_mensaje_administracion(request, mensaje_id):
	mensaje = get_object_or_404(MensajeActualizacion, pk=mensaje_id, modulo=MENSAJE_ADMINISTRACION)
	retirado = MensajeActualizacion.objects.filter(pk=mensaje.pk, retirado_en__isnull=True).update(
		retirado_en=timezone.now(),
	)
	if retirado:
		avisar_generadores({'tipo': 'mensajes_actualizados'})
	messages.success(request, 'Mensaje retirado del generador.' if retirado else 'Este mensaje ya estaba retirado.')
	return redirect('mensajes_administracion')


@staff_member_required(login_url='login')
@require_POST
def eliminar_mensaje_administracion(request, mensaje_id):
	mensaje = get_object_or_404(MensajeActualizacion, pk=mensaje_id, modulo=MENSAJE_ADMINISTRACION)
	mensaje.delete()
	avisar_generadores({'tipo': 'mensajes_actualizados'})
	messages.success(request, 'Mensaje eliminado definitivamente.')
	return redirect('mensajes_administracion')


@staff_member_required(login_url='login')
def temporadas_administracion(request):
	temporadas = Temporada.objects.all()
	temporada_activa = Temporada.objects.filter(activa=True).first()
	return render(request, 'vistas/temporadas_administracion.html', {
		'temporadas': temporadas,
		'temporada_activa': temporada_activa,
	})


@staff_member_required(login_url='login')
@require_POST
@transaction.atomic
def guardar_temporada(request):
	nombre = request.POST.get('nombre', '').strip()
	try:
		anio_inicio = int(request.POST.get('anio_inicio', 2026))
		anio_fin = int(request.POST.get('anio_fin', 2027))
	except (ValueError, TypeError):
		messages.error(request, 'Años de temporada inválidos.')
		return redirect('temporadas_administracion')

	if not 2020 <= anio_inicio <= 2050 or anio_fin != anio_inicio + 1:
		messages.error(request, 'El año inicial debe estar entre 2020 y 2050 y el término debe ser el año siguiente.')
		return redirect('temporadas_administracion')
	if not nombre:
		nombre = f"{anio_inicio} - {anio_fin}"

	es_activa = request.POST.get('activa') == 'true'
	if not es_activa and Temporada.objects.filter(nombre=nombre, activa=True).exists():
		messages.error(request, 'Activa otra temporada antes de desactivar la actual.')
		return redirect('temporadas_administracion')

	temporada, creada = Temporada.objects.update_or_create(
		nombre=nombre,
		defaults={
			'anio_inicio': anio_inicio,
			'anio_fin': anio_fin,
			'activa': es_activa,
		}
	)

	messages.success(request, f"Temporada '{temporada.nombre}' guardada exitosamente.")
	return redirect('temporadas_administracion')


@staff_member_required(login_url='login')
@require_POST
@transaction.atomic
def activar_temporada(request, temporada_id):
	temporada = get_object_or_404(Temporada, pk=temporada_id)
	if not 2020 <= temporada.anio_inicio <= 2050 or temporada.anio_fin != temporada.anio_inicio + 1:
		messages.error(request, 'Corrige los años de esta temporada antes de activarla.')
		return redirect('temporadas_administracion')
	temporada.activa = True
	temporada.save()
	messages.success(request, f"Temporada '{temporada.nombre}' activada exitosamente.")
	return redirect('temporadas_administracion')


# Vista PTI
@method_decorator(login_required, name='dispatch')
class PTIView(View):
	def get(self, request):
		context = {
			'campos_preview_pti': _CAMPOS_VISTA_PREVIA_PTI,
			'pesos': Peso.objects.all(),
			'packings': Packing.objects.all(),
			'cat_sags': CategoriaSAG.objects.all(),
			'productores': Productor.objects.all(),
			'variedades': Variedad.objects.all(),
			'lotes': Lote.objects.all(),
			'variedades_imprime': VariedadImprime.objects.all(),
			'colores': Color.objects.all(),
			'gtins': GTIN.objects.all(),
			'tipos_embalaje': TipoEmbalaje.objects.all(),
			'calibres': Calibre.objects.filter(solo_ventana_uva=False),
			'sdps': SDP.objects.all(),
			'catalog_models': _catalogos_uva(incluir_recibidor=False),
			'etiqueta': None,
		}
		return render(request, 'vistas/pti.html', context)

	def post(self, request):
		# Filtrado ejemplo: variedad_imprime depende de variedad
		variedad_id = request.POST.get('variedad')
		variedad_imprime_qs = VariedadImprime.objects.filter(variedadvariedadimprime_variedad__variedad_id=variedad_id)
		context = {
			'campos_preview_pti': _CAMPOS_VISTA_PREVIA_PTI,
			'catalog_models': _catalogos_uva(incluir_recibidor=False),
			'pesos': Peso.objects.all(),
			'packings': Packing.objects.all(),
			'cat_sags': CategoriaSAG.objects.all(),
			'productores': Productor.objects.all(),
			'variedades': Variedad.objects.all(),
			'lotes': Lote.objects.all(),
			'variedades_imprime': variedad_imprime_qs,
			'colores': Color.objects.all(),
			'gtins': GTIN.objects.all(),
			'tipos_embalaje': TipoEmbalaje.objects.all(),
			'calibres': Calibre.objects.filter(solo_ventana_uva=False),
			'sdps': SDP.objects.all(),
		}
		# Previsualización dinámica (datos)
		etiqueta = {
			'peso': Peso.objects.get(id=request.POST.get('peso')).dato if request.POST.get('peso') else '',
			'packing': Packing.objects.get(id=request.POST.get('packing')).dato if request.POST.get('packing') else '',
			'productor': Productor.objects.get(id=request.POST.get('productor')).dato if request.POST.get('productor') else '',
			'variedad': Variedad.objects.get(id=request.POST.get('variedad')).dato if request.POST.get('variedad') else '',
			'lote': Lote.objects.get(id=request.POST.get('lote')).dato if request.POST.get('lote') else '',
			'gtin': GTIN.objects.get(id=request.POST.get('gtin')).gtin if request.POST.get('gtin') else '',
		}

		# URL de preview (PNG con coordenadas)
		params = {
			'peso': request.POST.get('peso'),
			'packing': request.POST.get('packing'),
			'cat_sag': request.POST.get('cat_sag'),
			'fecha_agricola': request.POST.get('fecha_agricola'),
			'linea': request.POST.get('linea'),
			'productor': request.POST.get('productor'),
			'variedad': request.POST.get('variedad'),
			'lote': request.POST.get('lote'),
			'variedad_imprime': request.POST.get('variedad_imprime'),
			'color': request.POST.get('color'),
			'gtin': request.POST.get('gtin'),
			'tipo_embalaje': request.POST.get('tipo_embalaje'),
			'calibre_sag': request.POST.get('calibre_sag'),
			'sdp': request.POST.get('sdp'),
		}
		params = {k: v for k, v in params.items() if v not in (None, "")}
		context['preview_url'] = reverse('pti_preview_png') + "?" + urlencode(params)

		context['etiqueta'] = etiqueta
		return render(request, 'vistas/pti.html', context)


# Vista Ventana
@method_decorator(login_required, name='dispatch')
class VentanaView(View):
	def get(self, request):
		catalog_models = [
			{"key": k, "label": v["label"]}
			for k, v in CATALOG_REGISTRY.items()
			if not str(k).strip().endswith("_citrico")
		]
		catalog_models.sort(key=lambda x: x["label"])
		context = {
			'recibidores': Recibidor.objects.all(),
			'pesos': Peso.objects.all(),
			'packings': Packing.objects.all(),
			'productores': Productor.objects.all(),
			'variedades': Variedad.objects.all(),
			'lotes': Lote.objects.all(),
			'tipos_embalaje': TipoEmbalaje.objects.all(),
			'calibres': Calibre.objects.all(),
			'cantidad_cajas': Cantidad_Cajas.objects.all(),
			'catalog_models': catalog_models,
			'campos_preview_uva': CAMPOS_PREVIEW_UVA,
			'etiqueta': None,
		}
		return render(request, 'vistas/ventana.html', context)

	def post(self, request):
		catalog_models = [
			{"key": k, "label": v["label"]}
			for k, v in CATALOG_REGISTRY.items()
			if not str(k).strip().endswith("_citrico")
		]
		catalog_models.sort(key=lambda x: x["label"])
		context = {
			'recibidores': Recibidor.objects.all(),
			'pesos': Peso.objects.all(),
			'packings': Packing.objects.all(),
			'productores': Productor.objects.all(),
			'variedades': Variedad.objects.all(),
			'lotes': Lote.objects.all(),
			'tipos_embalaje': TipoEmbalaje.objects.all(),
			'calibres': Calibre.objects.all(),
			'cantidad_cajas': Cantidad_Cajas.objects.all(),
			'catalog_models': catalog_models,
		}
		etiqueta = {
			'recibidor': Recibidor.objects.get(id=request.POST.get('recibidor')).dato if request.POST.get('recibidor') else '',
			'peso': Peso.objects.get(id=request.POST.get('peso')).dato if request.POST.get('peso') else '',
			'packing': Packing.objects.get(id=request.POST.get('packing')).dato if request.POST.get('packing') else '',
			'productor': str(Productor.objects.get(id=request.POST.get('productor'))) if request.POST.get('productor') else '',
			'variedad': Variedad.objects.get(id=request.POST.get('variedad')).dato if request.POST.get('variedad') else '',
			'lote': Lote.objects.get(id=request.POST.get('lote')).dato if request.POST.get('lote') else '',
			'cantidad_cajas': Cantidad_Cajas.objects.get(id=request.POST.get('cantidad_cajas')).cantidad if request.POST.get('cantidad_cajas') else '',
		}
		params = {
			'recibidor': request.POST.get('recibidor'),
			'packing': request.POST.get('packing'),
			'productor': request.POST.get('productor'),
			'variedad': request.POST.get('variedad'),
			'variedad_imprime': request.POST.get('variedad_imprime'),
			'tipo_embalaje': request.POST.get('tipo_embalaje'),
			'calibre_sag': request.POST.get('calibre_sag'),
			'sdp': request.POST.get('sdp'),
			'cantidad_cajas': request.POST.get('cantidad_cajas'),
			'fecha_agricola': request.POST.get('fecha_agricola'),
			'linea': request.POST.get('linea'),
			'lote_txt': etiqueta.get('lote', ''),
		}
		params = {k: v for k, v in params.items() if v not in (None, "")}
		context['preview_url'] = reverse('ventana_preview_png') + "?" + urlencode(params)
		context['etiqueta'] = etiqueta
		return render(request, 'vistas/ventana.html', context)

def safe_get(Model, pk, field=None):
    """
    Devuelve texto seguro desde un modelo.
    Si pk es None o no existe -> devuelve ""
    """
    if not pk:
        return ""
    try:
        obj = Model.objects.get(pk=pk)
    except Model.DoesNotExist:
        return ""
    return getattr(obj, field) if field else str(obj)


CAMPOS_PREVIEW_UVA = (
	('recibidor', 'Recibidor'),
	('packing', 'Packing'),
	('productor', 'Productor'),
	('variedad', 'Variedad de campo'),
	('lote', 'Lote'),
	('variedad_imprime', 'Variedad Imprime'),
	('tipo_embalaje', 'Tipo de Embalaje'),
	('calibre_sag', 'Calibre SAG'),
	('sdp', 'SDP'),
	('cantidad_cajas', 'Cantidad de Cajas'),
	('fecha_agricola', 'Fecha Agrícola'),
	('linea', 'Línea'),
)

CAMPOS_PREVIEW_CITRICO = tuple((campo, etiqueta) for campo, etiqueta, _, _ in CATALOGOS_VENTANA_CITRICO) + (
	('lote_txt', 'Lote'),
	('fecha_agricola', 'Fecha Agrícola'),
	('linea', 'Línea'),
)


@method_decorator(login_required, name="dispatch")
class VentanaCitricoView(View):
    template_name = "vistas/ventana_citrico.html"

    def base_context(self):
        catalog_models = [
            {"key": k, "label": v["label"]}
            for k, v in CATALOG_REGISTRY.items()
            if str(k).strip().endswith("_citrico")
        ]

        return {
            "recibidores": recibidor_citrico.objects.all(),
            "pesos": Peso.objects.all(),
            "packings": packing_citrico.objects.all(),
            "productores": productor_citrico.objects.all(),
            "variedades": variedad_citrico.objects.all(),
            "lotes": Lote.objects.all(),
            "tipos_embalaje": tipo_embalaje_citrico.objects.all(),
            "calibres": calibre_citrico.objects.all(),
            "cantidad_cajas": cantidad_cajas_citrico.objects.all(),
            "catalog_models": catalog_models,
            "campos_preview_citrico": CAMPOS_PREVIEW_CITRICO,
        }


    def get(self, request):
        context = self.base_context()
        context["etiqueta"] = None
        return render(request, self.template_name, context)

    def post(self, request):
        context = self.base_context()

        etiqueta = {
            "recibidor": safe_get(
                recibidor_citrico, request.POST.get("recibidor"), "recibidor"
            ),
            "peso": safe_get(Peso, request.POST.get("peso"), "dato"),
            "packing": safe_get(
                packing_citrico, request.POST.get("packing"), "packing"
            ),
            "productor": safe_get(
                productor_citrico, request.POST.get("productor")
            ),
            "variedad": safe_get(
                variedad_citrico, request.POST.get("variedad"), "variedad"
            ),
            "lote": safe_get(Lote, request.POST.get("lote"), "dato"),
            "tipo_embalaje": safe_get(
                tipo_embalaje_citrico,
                request.POST.get("tipo_embalaje"),
                "tipo_embalaje",
            ),
            "calibre": safe_get(
                calibre_citrico, request.POST.get("calibre_sag")
            ),
            "cantidad_cajas": safe_get(
                cantidad_cajas_citrico,
                request.POST.get("cantidad_cajas"),
                "cantidad_cajas",
            ),
        }

        params = {
            "recibidor": request.POST.get("recibidor"),
            "packing": request.POST.get("packing"),
            "productor": request.POST.get("productor"),
            "variedad": request.POST.get("variedad"),
            "tipo_embalaje": request.POST.get("tipo_embalaje"),
            "calibre_sag": request.POST.get("calibre_sag"),
            "cantidad_cajas": request.POST.get("cantidad_cajas"),
            "fecha_agricola": request.POST.get("fecha_agricola"),
            "linea": request.POST.get("linea"),
            "lote_txt": etiqueta.get("lote", ""),
        }

        params = {k: v for k, v in params.items() if v}

        context["preview_url"] = (
            reverse("ventana_citrico_preview_png") + "?" + urlencode(params)
        )
        context["etiqueta"] = etiqueta

        return render(request, self.template_name, context)

# Vista Ventana Uva
@method_decorator(login_required, name='dispatch')
class VentanaUvaView(View):
	def get(self, request):
		catalog_models = [
			{"key": k, "label": v["label"]}
			for k, v in CATALOG_REGISTRY.items()
			if not str(k).strip().endswith("_citrico")
		]
		catalog_models.sort(key=lambda x: x["label"])

		context = {
			'recibidores': Recibidor.objects.all(),
			'pesos': Peso.objects.all(),
			'packings': Packing.objects.all(),
			'cat_sags': CategoriaSAG.objects.all(),
			'productores': Productor.objects.all(),
			'variedades': Variedad.objects.all(),
			'lotes': Lote.objects.all(),
			'variedades_imprime': VariedadImprime.objects.all(),
			'colores': Color.objects.all(),
			'tipos_embalaje': TipoEmbalaje.objects.all(),
			'calibres': Calibre.objects.all(),
			'sdps': SDP.objects.all(),
			'cantidad_cajas': Cantidad_Cajas.objects.all(),
			'catalog_models': catalog_models,
			'campos_preview_uva': CAMPOS_PREVIEW_UVA,
			'etiqueta': None,
		}
		return render(request, 'vistas/ventana_uva.html', context)

	def post(self, request):
		variedad_id = request.POST.get('variedad')
		variedad_imprime_qs = VariedadImprime.objects.filter(variedadvariedadimprime_variedad__variedad_id=variedad_id)
		catalog_models = [
			{"key": k, "label": v["label"]}
			for k, v in CATALOG_REGISTRY.items()
			if not str(k).strip().endswith("_citrico")
		]
		catalog_models.sort(key=lambda x: x["label"])

		context = {
			'recibidores': Recibidor.objects.all(),
			'pesos': Peso.objects.all(),
			'packings': Packing.objects.all(),
			'cat_sags': CategoriaSAG.objects.all(),
			'productores': Productor.objects.all(),
			'variedades': Variedad.objects.all(),
			'lotes': Lote.objects.all(),
			'variedades_imprime': variedad_imprime_qs,
			'colores': Color.objects.all(),
			'tipos_embalaje': TipoEmbalaje.objects.all(),
			'calibres': Calibre.objects.all(),
			'sdps': SDP.objects.all(),
			'cantidad_cajas': Cantidad_Cajas.objects.all(),
			'catalog_models': catalog_models,
			'campos_preview_uva': CAMPOS_PREVIEW_UVA,
		}
		etiqueta = {
			'recibidor': Recibidor.objects.get(id=request.POST.get('recibidor')).dato if request.POST.get('recibidor') else '',
			'peso': Peso.objects.get(id=request.POST.get('peso')).dato if request.POST.get('peso') else '',
			'packing': Packing.objects.get(id=request.POST.get('packing')).dato if request.POST.get('packing') else '',
			'productor': Productor.objects.get(id=request.POST.get('productor')).dato if request.POST.get('productor') else '',
			'variedad': Variedad.objects.get(id=request.POST.get('variedad')).dato if request.POST.get('variedad') else '',
			'lote': Lote.objects.get(id=request.POST.get('lote')).dato if request.POST.get('lote') else '',
			'cantidad_cajas': Cantidad_Cajas.objects.get(id=request.POST.get('cantidad_cajas')).cantidad if request.POST.get('cantidad_cajas') else '',
		}
		params = {
			'recibidor': request.POST.get('recibidor'),
			'packing': request.POST.get('packing'),
			'productor': request.POST.get('productor'),
			'variedad': request.POST.get('variedad'),
			'variedad_imprime': request.POST.get('variedad_imprime'),
			'tipo_embalaje': request.POST.get('tipo_embalaje'),
			'calibre_sag': request.POST.get('calibre_sag'),
			'sdp': request.POST.get('sdp'),
			'cantidad_cajas': request.POST.get('cantidad_cajas'),
			'fecha_agricola': request.POST.get('fecha_agricola'),
			'linea': request.POST.get('linea'),
			'lote': request.POST.get('lote'),
		}
		params = {k: v for k, v in params.items() if v not in (None, "")}
		context['preview_url'] = reverse('ventana_uva_preview_png') + "?" + urlencode(params)
		context['etiqueta'] = etiqueta
		return render(request, 'vistas/ventana_uva.html', context)
