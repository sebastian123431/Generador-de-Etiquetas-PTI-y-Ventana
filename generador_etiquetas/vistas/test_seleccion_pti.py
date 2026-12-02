from base64 import b64decode
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from etiquetasapp.models import (
    Calibre, CategoriaSAG, Color, GTIN, Lote, Packing, Peso, Productor, ReglaCodigoBolsa, SDP, Temporada,
    TipoEmbalaje, Trazabilidad, Ubicacion, Variedad, VariedadImprime, VariedadImprime_GTIN,
    VariedadVariedadImprime_variedad,
)
from vistas.views import _pack_date_strings, _voice_pick


class ReglasPtiWebTests(TestCase):
    def test_fecha_agricola_de_la_temporada_y_voice_pick(self):
        Temporada.objects.create(nombre='2026/2027', anio_inicio=2026, anio_fin=2027, activa=True)
        self.assertEqual(_pack_date_strings('0119'), ('Nov 19', '261119'))
        self.assertEqual(_pack_date_strings('0301'), ('Jan 01', '270101'))
        self.assertEqual(_pack_date_strings('0429'), ('ERROR', 'ERROR'))
        self.assertEqual(_pack_date_strings('0801'), ('ERROR', 'ERROR'))
        self.assertEqual(_pack_date_strings(''), ('ERROR', 'ERROR'))
        self.assertEqual(_voice_pick('17808771840220', '119072530102'), '8843')

    def test_filtros_de_trazabilidad_y_peso_fijo(self):
        Temporada.objects.create(nombre='2026/2027', anio_inicio=2026, anio_fin=2027, activa=True)
        vicuna = Ubicacion.objects.create(
            region='Coquimbo', provincia='Elqui', comuna='Vicuña',
            ggn='4049928844026', gln='7808771800019',
        )
        productor = Productor.objects.create(dato='El Tambito', CSG='119072', ubicacion=vicuna)
        variedad = Variedad.objects.create(dato='Applause')
        lote = Lote.objects.create(dato='0102')
        packing = Packing.objects.create(dato='P. Maitencillo', codigo_sector='127', csp=107135)
        ensayo = VariedadImprime.objects.create(dato='Applause', var_interno='53')
        sin_vinculo = VariedadImprime.objects.create(dato='Otra impresión', var_interno='54')
        sdp = SDP.objects.create(dato='49510', ubicacion=vicuna)
        color = Color.objects.create(nombre='Table Grapes, Green Seedless')
        for impresion in (ensayo, sin_vinculo):
            Trazabilidad.objects.create(
                productor=productor, variedad=variedad, lote=lote, variedad_imprime=impresion,
                sdp=sdp, color=color,
            )
        VariedadVariedadImprime_variedad.objects.create(variedad=variedad, variedad_imprime=ensayo)
        gtin_variable = GTIN.objects.create(gtin='17808771840220', plu='4022', cod_bolsa='0895397001781')
        gtin_fijo = GTIN.objects.create(gtin='07808771840220', peso_fijo=True)
        for impresion, gtin in ((ensayo, gtin_variable), (ensayo, gtin_fijo), (sin_vinculo, gtin_fijo)):
            VariedadImprime_GTIN.objects.create(variedad_imprime=impresion, gtin=gtin)
        GTIN.objects.create(gtin='07808771840221', peso_fijo=True)
        TipoEmbalaje.objects.create(dato='BP')
        tipo_fijo = TipoEmbalaje.objects.create(dato='CLAMSHELL', peso_fijo=True)
        Peso.objects.create(dato='18 lb')
        CategoriaSAG.objects.create(nombre='Cat 1')
        Calibre.objects.create(dato='XXJ')

        self.client.force_login(get_user_model().objects.create_user('operador'))
        opciones_url = reverse('pti_preview_options')
        datos = self.client.get(opciones_url).json()
        self.assertEqual(datos['seleccion']['gtin'], gtin_variable.pk)
        self.assertEqual(datos['opciones']['packing'], [{'id': packing.pk, 'texto': '127 P. Maitencillo'}])
        self.assertEqual(datos['seleccion']['sdp'], sdp.pk)
        self.assertEqual(datos['seleccion']['color'], color.pk)
        fijos = self.client.get(opciones_url, {'es_peso_fijo': '1'}).json()
        self.assertEqual(fijos['seleccion']['tipo_embalaje'], tipo_fijo.pk)
        self.assertEqual(fijos['opciones']['gtin'], [{'id': gtin_fijo.pk, 'texto': gtin_fijo.gtin}])
        self.assertEqual(fijos['opciones']['variedad_imprime'], [{'id': ensayo.pk, 'texto': f'{ensayo.var_interno} {ensayo.dato}'}])
        params = {**datos['seleccion'], 'gtin': gtin_fijo.pk, 'catalogo': '1', 'linea': '01'}
        self.assertEqual(self.client.get(reverse('pti_preview_png'), params).status_code, 400)

        # El simulador devuelve la imagen y los valores de la misma selección.
        params.update(gtin=gtin_variable.pk, desglose='1', fecha_agricola='0119')
        with patch('vistas.views.render_pti_csharp', return_value=b'\x89PNG-de-prueba') as render:
            response = self.client.get(reverse('pti_preview_png'), params)
        self.assertEqual(response.status_code, 200)
        resultado = response.json()
        self.assertEqual(b64decode(resultado['imagen']), b'\x89PNG-de-prueba')
        zonas = {
            zona['zona']: {campo['nombre']: campo['valor'] for campo in zona['campos']}
            for zona in resultado['zonas']
        }
        render_data = render.call_args.args[0]
        self.assertEqual((render_data['location'], render_data['ggn'], render_data['gln']), ('', '', ''))
        self.assertEqual(zonas['gs1']['(10) Código de lote'], render_data['lot'])
        self.assertEqual(zonas['gs1']['Código interno de variedad'], '53')
        self.assertEqual(zonas['formato']['Fecha agrícola / Lote y línea'], '0119 / 010201')
        self.assertEqual(zonas['bolsa']['Código de bolsa'], '0895397001781')
        self.assertEqual(zonas['fecha-voz']['Voice Pick Code'], '8843')

        params.pop('desglose')
        with patch('vistas.views.render_pti_csharp', return_value=b'\x89PNG-de-prueba') as render:
            params['fecha_agricola'] = '0431'
            response = self.client.get(reverse('pti_preview_png'), params)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['X-PTI-Advertencia'], 'fecha_invalida')
            self.assertEqual(render.call_args.args[0]['pack_date'], 'ERROR')

            params['fecha_agricola'] = '0119'
            response = self.client.get(reverse('pti_preview_png'), params)
            self.assertEqual(response.headers['X-PTI-Advertencia'], 'origen_incompleto')

            packing.ubicacion = vicuna
            packing.save(update_fields=['ubicacion'])
            response = self.client.get(reverse('pti_preview_png'), params)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('X-PTI-Advertencia', response.headers)
            self.assertEqual(response.headers['X-PTI-Origen-Bolsa'], 'gtin')

            enlace = VariedadImprime_GTIN.objects.get(gtin=gtin_variable, variedad_imprime=ensayo)
            regla = ReglaCodigoBolsa.objects.create(
                gtin=gtin_variable, tipo_embalaje_id=params['tipo_embalaje'],
                enlace_variedad=enlace, codigo='0019260000781',
            )
            response = self.client.get(reverse('pti_preview_png'), params)
            self.assertEqual(response.headers['X-PTI-Origen-Bolsa'], 'variedad')
            self.assertEqual(response.headers['X-PTI-Codigo-Bolsa'], '0019260000781')
            self.assertEqual(render.call_args.args[0]['cod_bolsa'], '0019260000781')

            regla.delete()
            gtin_variable.cod_bolsa = '0000000000000'
            gtin_variable.save(update_fields=['cod_bolsa'])
            response = self.client.get(reverse('pti_preview_png'), params)
            self.assertEqual(response.headers['X-PTI-Origen-Bolsa'], 'faltante')
            self.assertNotIn('X-PTI-Codigo-Bolsa', response.headers)
            self.assertTrue(render.call_args.args[0]['omitir_codigo_bolsa'])
