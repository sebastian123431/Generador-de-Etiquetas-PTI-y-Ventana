from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path

from etiquetasapp.models import GTIN, TipoEmbalaje, Trazabilidad, Variedad, VariedadImprime
from etiquetasapp.trazabilidad_vicuna import filtrar_catalogo_vicuna


ORDEN_VOICE_PICK = {
    'peso': ('18 lb - 8,2 kg', '20 lb - 9,1 kg', '16 lb - 7,3 kg', '4,5 kg', '5 kg', '9 kg'),
    'packing': (
        '120', '122', '123', '124', '126', '127', '128', '129', '130', '131',
        '132', '133', '134', '135', '136', '137', '138', '139', '140', '141',
        '142', '143', '144', '146', '147',
    ),
    'tipo_embalaje': (
        'BP', 'BSUAC', 'BSUBI', 'BSUCH', 'BSUDR', 'BSUG2', 'BSUGF', 'BSU01', 'BSU02',
        'BSUBIRD', 'BSUPF', 'BSURD', 'BSUSC', 'BSUSF', 'BSUSG', 'BSUSS', 'BSUSW',
        'BWM01', 'BWR', 'BZUAC', 'BZUALDI', 'BZUG1', 'BZUG2', 'BZUHB', 'BZUNF', 'BZU01', 'BZU01KR',
        'BZUTI', 'PPS', 'PPZ', 'SL', 'GRANEL', 'CL15', 'CL27', 'CL29', 'CL38BI',
        'CL38BIW', 'CL38C', 'CL38D', 'CL38DBI', 'CL38GF', 'CL38KR', 'CL38S', 'CL38W',
        'CL38WE', 'PG15',
    ),
    'calibre': (
        'XXXJ', 'XXJ', 'XJ', 'J', 'D', 'V', 'A', 'R', 'T', 'XXL', 'XL', 'L', 'M', 'JJ', 'DD', 'VV', 'AA', 'RR',
        'R10', 'AA11', 'A22', 'VV33', 'V44', 'DD55', 'D66', 'JJ77', 'J88',
    ),
    'cantidad_cajas': ('75', '80', '85', '90', '95', '102', '105', '108', '112', '114', '115', '140', '170'),
    'color': (
        'Table Grapes, Black Seedless', 'Table Grapes, Green Seedless',
        'Table Grapes, Red Seedless', 'Table Grapes, Red Seeded',
    ),
    'variedad_citrico': ('ORONULE', 'OROGRANDE', 'CLEMENULE', 'TANGO'),
    'recibidor_citrico': (
        'SUN PACIFIC', 'HALO', 'KOPKE', 'PACIFIC TRELLIS', 'PROCITRUS', 'SIERRA PRODUCE', 'WONDERFULL',
    ),
    'productor_citrico': ('El Tambito', 'Huancara', 'La Estancia', 'El Guanaco'),
    'packing_citrico': ('RÍO BLANCO COQUIMBO', 'COMPAÑÍA FRIGORÍFICA DEL NORTE SPA'),
    'calibre_citrico': ('1', '2', '3', '4', '5', '5A', '1XX', '1X'),
    'tipo_embalaje_citrico': (
        'CG145A', 'CG150A', 'CG163A', 'CG150S', 'CG163S',
        'CG145APM', 'CG150APM', 'CG163APM', 'CG150SPM', 'CG163SPM',
    ),
    'cantidad_cajas_citrico': ('65', '70', '72'),
}


def aplicar_orden_catalogo(registros, ids, clave):
    if not ids:
        return registros

    posiciones = {pk: posicion for posicion, pk in enumerate(ids)}
    return sorted(registros, key=lambda registro: posiciones.get(clave(registro), len(posiciones)))


def ordenar_como_voice_pick(catalogo, registros, texto):
    referencia = ORDEN_VOICE_PICK.get(catalogo)
    if not referencia:
        return registros

    def clave(registro):
        nombre = str(texto(registro)).strip().casefold()
        if catalogo == 'packing':
            return nombre.partition(' ')[0]
        return nombre

    return aplicar_orden_catalogo(registros, [nombre.casefold() for nombre in referencia], clave)


def clave_orden(catalogo, *seleccion):
    return ':'.join(str(valor) for valor in (catalogo, *seleccion))


def ordenar_publicados(registros, ordenes, catalogo, *seleccion, clave):
    base = aplicar_orden_catalogo(list(registros), ordenes.get(catalogo), clave)
    if not seleccion:
        return base
    return aplicar_orden_catalogo(base, ordenes.get(clave_orden(catalogo, *seleccion)), clave)


def _nombre_original(texto):
    texto = ' '.join(texto.replace('_', ' ').split())
    return texto.replace(' ™', '™').replace(' ®', '®').casefold()


@lru_cache(maxsize=1)
def _referencia_original():
    # Extraído de Catrastro.xml y de los formularios PTI y Ventana Uva del Voice Pick Code.
    with (Path(__file__).parent / 'datos' / 'orden_voice_pick.json').open(encoding='utf-8') as archivo:
        datos = json.load(archivo)
    catastro = defaultdict(list)
    for csg, variedad, lote, sdp in datos['catastro']:
        variedad = _nombre_original(variedad)
        catastro['variedad', csg].append(variedad)
        catastro['lote', csg, variedad].append(lote)
        if sdp:
            catastro['sdp', csg, variedad, lote].append(sdp)
    return catastro, datos


def ordenes_dependientes(catalogos):
    catastro, datos = _referencia_original()
    resultado = {}

    def registrar(clave, referencia, ids):
        encontrados = list(dict.fromkeys(ids[texto] for texto in referencia if texto in ids))
        if encontrados:
            resultado[clave] = encontrados

    if 'tipo_embalaje' in catalogos:
        # En Ventana Uva el original ubica BSUPF inmediatamente antes de BSUBIRD.
        referencia = list(ORDEN_VOICE_PICK['tipo_embalaje'])
        referencia.remove('BSUPF')
        referencia.insert(referencia.index('BSUBIRD'), 'BSUPF')
        registrar(clave_orden('tipo_embalaje', 'uva'), map(_nombre_original, referencia), {
            _nombre_original(dato): pk for pk, dato in TipoEmbalaje.objects.values_list('pk', 'dato')
        })

    if catalogos.intersection(('variedad', 'lote', 'sdp')):
        relaciones = filtrar_catalogo_vicuna(Trazabilidad.objects.all()).values_list(
            'productor_id', 'productor__CSG', 'variedad_id', 'variedad__dato', 'lote_id', 'lote__dato',
            'sdp_id', 'sdp__dato',
        )
        grupos = defaultdict(dict)
        claves = {}
        for pid, csg, vid, variedad, lid, lote, sid, sdp in relaciones:
            nombre = _nombre_original(variedad)
            for campo, seleccion, original, dato, pk in (
                ('variedad', (pid,), (csg,), nombre, vid),
                ('lote', (pid, vid), (csg, nombre), lote.strip(), lid),
                ('sdp', (pid, vid, lid), (csg, nombre, lote.strip()), sdp.strip(), sid),
            ):
                if campo in catalogos:
                    clave = clave_orden(campo, *seleccion)
                    grupos[clave][dato] = pk
                    claves[clave] = (campo, *original)
        for clave, ids in grupos.items():
            registrar(clave, catastro.get(claves[clave], ()), ids)

    if catalogos.intersection(('variedad_imprime', 'gtin')):
        impresiones = {
            _nombre_original(f'{codigo} {dato}'): pk
            for pk, codigo, dato in VariedadImprime.objects.values_list('pk', 'var_interno', 'dato')
        }
        if 'variedad_imprime' in catalogos:
            for pk, nombre in Variedad.objects.values_list('pk', 'dato'):
                for modulo in ('pti', 'uva'):
                    referencia = datos[f'impresiones_{modulo}'].get(nombre.strip().upper(), ())
                    registrar(clave_orden('variedad_imprime', modulo, pk), map(_nombre_original, referencia), impresiones)
        if 'gtin' in catalogos:
            gtins = defaultdict(dict)
            for pk, gtin, fijo in GTIN.objects.values_list('pk', 'gtin', 'peso_fijo'):
                gtins[str(int(fijo))][gtin.strip().zfill(14)] = pk
            for modo, listas in datos['gtins'].items():
                for impresion, referencia in listas.items():
                    imp_id = impresiones.get(_nombre_original(impresion))
                    if imp_id is not None:
                        registrar(clave_orden('gtin', imp_id, modo), (gtin.zfill(14) for gtin in referencia), gtins[modo])

    return resultado
