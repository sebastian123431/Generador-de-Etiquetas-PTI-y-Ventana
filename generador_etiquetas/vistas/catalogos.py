from etiquetasapp.models import (
    Calibre, Cantidad_Cajas, CategoriaSAG, Color, GTIN, Lote, Packing, Peso, Productor,
    Recibidor, SDP, TipoEmbalaje, Variedad, VariedadImprime, calibre_citrico, cantidad_cajas_citrico,
    packing_citrico, productor_citrico, recibidor_citrico, tipo_embalaje_citrico, variedad_citrico,
)
from etiquetasapp.trazabilidad_vicuna import filtrar_catalogo_vicuna
from .models import OrdenCatalogo
from .orden_catalogos import aplicar_orden_catalogo, ordenes_dependientes, ordenar_como_voice_pick


CATALOG_REGISTRY = {
	"peso": {
		"model": Peso,
		"label": "Peso",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Dato", "placeholder": "8.5 kg 10 lb"},
		],
	},
	"productor": {
		"model": Productor,
		"label": "Productor",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Dato", "placeholder": "401 sweet globe"},
			{"name": "CSG", "label": "CSG", "placeholder": ""},
		],
	},
	"gtin": {
		"model": GTIN,
		"label": "GTIN",
		"display": "gtin",
		"fields": [
			{"name": "gtin", "label": "GTIN", "ayuda": "Digita el código indicado para la bolsa, incluidos los ceros iniciales."},
			{"name": "plu", "label": "PLU (4 dígitos)"},
			{"name": "cod_bolsa", "label": "Código de bolsa habitual",
			 "ayuda": "Copia el número debajo del código de barras de la bolsa."},
		],
	},
	"packing": {
		"model": Packing,
		"label": "Packing",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Dato", "placeholder": "maitencillo"},
			{"name": "codigo_sector", "label": "Código de sector", "placeholder": "127"},
			{"name": "csp", "label": "CSP", "placeholder": ""},
		],
	},
	"variedad": {
		"model": Variedad,
		"label": "Variedad",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Nombre", "placeholder": "ARRA 15"},
		],
	},
	"tipo_embalaje": {
		"model": TipoEmbalaje,
		"label": "Tipo de embalaje",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Dato", "placeholder": "sl"},
		],
	},
	"cat_sag": {
		"model": CategoriaSAG,
		"label": "CAT (SAG)",
		"display": "nombre",
		"fields": [
			{"name": "nombre", "label": "Nombre", "placeholder": "normal"},
		],
	},
	"lote": {
		"model": Lote,
		"label": "Lote",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Dato", "placeholder": "0102"},
		],
	},
	"calibre": {
		"model": Calibre,
		"label": "Calibre (SAG)",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Dato", "placeholder": "XJ"},
		],
	},
	"variedad_imprime": {
		"model": VariedadImprime,
		"label": "Variedad Imprime",
		"display": "dato",
		"fields": [
			{"name": "var_interno", "label": "Var Interno", "placeholder": "11"},
			{"name": "dato", "label": "Dato", "placeholder": "Table Grapes, Green Seedless"},
		],
	},
	"sdp": {
		"model": SDP,
		"label": "SdP",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Dato", "placeholder": "105569"},
		],
	},
	"color": {
		"model": Color,
		"label": "Color",
		"display": "nombre",
		"fields": [
			{"name": "nombre", "label": "Nombre", "placeholder": "Arrafifteen - arra 15"},
			{"name": "descripcion", "label": "Descripción", "placeholder": ""},
		],
	},
	"recibidor": {
		"model": Recibidor,
		"label": "Recibidor",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Dato", "placeholder": "Recibidor X"},
		],
	},
	"cantidad_cajas": {
		"model": Cantidad_Cajas,
		"label": "Cantidad de cajas",
		"display": "cantidad",
		"fields": [
			{"name": "cantidad", "label": "Cantidad de cajas"},
		],
	},
	# --- Cítricos (tablas *_citrico) ---
	"recibidor_citrico": {
		"model": recibidor_citrico,
		"label": "Recibidor (Cítrico)",
		"display": "recibidor",
		"fields": [
			{"name": "recibidor", "label": "Recibidor", "placeholder": "Recibidor X"},
		],
	},
	"productor_citrico": {
		"model": productor_citrico,
		"label": "Productor (Cítrico)",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Dato", "placeholder": "Productor"},
			{"name": "CSG", "label": "CSG", "placeholder": ""},
		],
	},
	"variedad_citrico": {
		"model": variedad_citrico,
		"label": "Variedad (Cítrico)",
		"display": "variedad",
		"fields": [
			{"name": "variedad", "label": "Variedad", "placeholder": "Navel"},
			{"name": "numero_interno", "label": "Número Interno", "placeholder": "11"},
		],
	},
	"packing_citrico": {
		"model": packing_citrico,
		"label": "Packing (Cítrico)",
		"display": "packing",
		"fields": [
			{"name": "packing", "label": "Packing", "placeholder": "Packing X"},
			{"name": "csp", "label": "CSP", "placeholder": "121224"},
		],
	},
	"calibre_citrico": {
		"model": calibre_citrico,
		"label": "Calibre (Cítrico)",
		"display": "dato",
		"fields": [
			{"name": "dato", "label": "Calibre", "placeholder": "5A"},
		],
	},
	"tipo_embalaje_citrico": {
		"model": tipo_embalaje_citrico,
		"label": "Tipo de embalaje (Cítrico)",
		"display": "tipo_embalaje",
		"fields": [
			{"name": "tipo_embalaje", "label": "Tipo de embalaje", "placeholder": "BOX"},
		],
	},
	"cantidad_cajas_citrico": {
		"model": cantidad_cajas_citrico,
		"label": "Cantidad de cajas (Cítrico)",
		"display": "cantidad_cajas",
		"fields": [
			{"name": "cantidad_cajas", "label": "Cantidad Cajas", "placeholder": "80"},
		],
	},
}


def _catalogo_queryset(entry):
	model = entry['model']
	orden = [entry['display'], 'pk']
	if model is Productor:
		orden.insert(0, '-CSG')
	elif model is VariedadImprime:
		orden.insert(0, 'var_interno')
	elif hasattr(model, 'orden'):
		orden.insert(0, 'orden')
	consulta = model.objects.order_by(*orden)
	return filtrar_catalogo_vicuna(consulta) if model in (Productor, SDP, Packing) else consulta


def _texto_catalogo(registro, campo):
	if isinstance(registro, GTIN):
		modalidad = "Peso fijo" if registro.peso_fijo else "Peso variable"
		return f"{registro} · {modalidad}"
	if isinstance(registro, VariedadImprime):
		return f"{registro.var_interno} {registro.dato}".strip()
	if isinstance(registro, Packing) and registro.codigo_sector:
		return f"{registro.codigo_sector} {registro.dato}"
	return str(getattr(registro, campo))


def _filas_ordenadas_catalogo(key, entry, ids_guardados):
	registros = list(_catalogo_queryset(entry))
	base = ordenar_como_voice_pick(key, registros, lambda registro: _texto_catalogo(registro, entry['display']))
	return aplicar_orden_catalogo(base, ids_guardados, lambda registro: registro.pk)


def filas_catalogo(clave):
    ids = OrdenCatalogo.objects.filter(pk=clave).values_list('ids', flat=True).first()
    return _filas_ordenadas_catalogo(clave, CATALOG_REGISTRY[clave], ids)


def ordenes_publicados(*catalogos):
    seleccion = catalogos or CATALOG_REGISTRY.keys()
    personalizados = dict(OrdenCatalogo.objects.filter(pk__in=seleccion).values_list('catalogo', 'ids'))
    resultado = {
        clave: [fila.pk for fila in _filas_ordenadas_catalogo(clave, CATALOG_REGISTRY[clave], personalizados.get(clave))]
        for clave in seleccion
    }
    # El orden manual prevalece también en las listas que dependen del origen.
    resultado.update(ordenes_dependientes(set(seleccion) - {clave for clave, ids in personalizados.items() if ids}))
    return resultado
