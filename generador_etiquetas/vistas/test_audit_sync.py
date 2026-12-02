import os
import re
import subprocess
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from etiquetasapp.models import (
    Calibre, Cantidad_Cajas, Color, GTIN, Lote, Packing, Peso, Productor,
    Recibidor, SDP, TipoEmbalaje, Trazabilidad, Ubicacion, Variedad,
    VariedadImprime, calibre_citrico, cantidad_cajas_citrico,
    packing_citrico, productor_citrico, recibidor_citrico,
    tipo_embalaje_citrico, variedad_citrico,
)
from etiquetasapp.trazabilidad_vicuna import filtrar_catalogo_vicuna, ubicaciones_vicuna
from etiquetasapp.views import UbicacionViewSet
from vistas.csharp_pti_renderer import render_pti_csharp
from vistas.origen_catalogo import ubicaciones_para
from vistas.seleccion_ventana import opciones_ventana_citrico, opciones_ventana_uva
from vistas.views import _valores_catalogo, CATALOG_REGISTRY


User = get_user_model()


class AuditSyncParityTestCase(TestCase):
    """
    Suite de verificación integral para los 6 puntos de auditoría y sincronización (R1 - R9)
    entre el cliente C# WinForms y la aplicación web Django.
    """

    def setUp(self):
        self.user = User.objects.create_user(username='tester_m1', password='test_password')
        self.client = Client()
        self.client.login(username='tester_m1', password='test_password')

        # Crear ubicaciones: una en Vicuña y otra fuera de Vicuña
        self.ubic_vicuna = Ubicacion.objects.create(
            region='Coquimbo', provincia='Elqui', comuna='Vicuña',
            ggn='4049928844026', gln='7808771800002', activo=True
        )
        self.ubic_copiapo = Ubicacion.objects.create(
            region='Atacama', provincia='Copiapó', comuna='Tierra Amarilla',
            ggn='1111111111111', gln='2222222222222', activo=True
        )

        # Catálogo Uva
        self.recibidor_uva = Recibidor.objects.create(dato='Recibidor Uva Test', activo=True)
        self.packing_uva = Packing.objects.create(
            dato='Packing Vicuña Test', csp=12345, ubicacion=self.ubic_vicuna, activo=True
        )
        self.productor_uva = Productor.objects.create(
            dato='Productor Vicuña Test', CSG='106958', ubicacion=self.ubic_vicuna, activo=True
        )
        self.variedad_uva = Variedad.objects.create(dato='RED GLOBE', activo=True)
        self.variedad_imp_uva = VariedadImprime.objects.create(
            dato='RED GLOBE IMP', var_interno='55', activo=True
        )
        self.tipo_emb_uva = TipoEmbalaje.objects.create(dato='Caja 8.2 kg', activo=True)
        self.calibre_uva = Calibre.objects.create(dato='XL', activo=True)
        self.sdp_uva = SDP.objects.create(dato='01', ubicacion=self.ubic_vicuna, activo=True)
        self.lote_uva = Lote.objects.create(dato='1001', activo=True)
        self.cant_cajas_uva = Cantidad_Cajas.objects.create(cantidad='100')
        self.peso_uva = Peso.objects.create(dato='8.2 kg', activo=True)

        # Catálogo Cítricos
        self.recibidor_cit, _ = recibidor_citrico.objects.get_or_create(recibidor='Recibidor Citrico Test')
        self.packing_cit, _ = packing_citrico.objects.get_or_create(packing='Packing Citrico Test', defaults={'csp': 67890})
        self.productor_cit, _ = productor_citrico.objects.get_or_create(dato='Productor Citrico Test', defaults={'CSG': '204567'})
        self.variedad_cit, _ = variedad_citrico.objects.get_or_create(variedad='CLEMENTINA_TEST', defaults={'numero_interno': '12'})
        self.tipo_emb_cit, _ = tipo_embalaje_citrico.objects.get_or_create(tipo_embalaje='Caja Citrico 15kg')
        self.calibre_cit, _ = calibre_citrico.objects.get_or_create(dato='1X_TEST')
        self.cant_cajas_cit, _ = cantidad_cajas_citrico.objects.get_or_create(cantidad_cajas='80_TEST')

    # --------------------------------------------------------------------------
    # R1 & R2: Preview Endpoints y Opciones
    # --------------------------------------------------------------------------
    def test_preview_uva_returns_200_png(self):
        """Verifica que /vistas/ventana-uva/preview.png retorne HTTP 200 con imagen PNG válida."""
        Trazabilidad.objects.create(
            productor=self.productor_uva, variedad=self.variedad_uva, lote=self.lote_uva,
            variedad_imprime=self.variedad_imp_uva, sdp=self.sdp_uva,
        )
        params = {
            'recibidor': self.recibidor_uva.pk,
            'packing': self.packing_uva.pk,
            'productor': self.productor_uva.pk,
            'variedad_imprime': self.variedad_imp_uva.pk,
            'tipo_embalaje': self.tipo_emb_uva.pk,
            'calibre_sag': self.calibre_uva.pk,
            'sdp': self.sdp_uva.pk,
            'lote': self.lote_uva.pk,
            'cantidad_cajas': self.cant_cajas_uva.pk,
            'fecha_agricola': '0101',
            'linea': '01',
        }
        url = reverse('ventana_uva_preview_png')
        response = self.client.get(url, params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertTrue(response.content.startswith(b'\x89PNG'), "Debe comenzar con cabecera PNG")

    def test_ventana_uva_usa_el_sdp_de_la_variedad_de_campo_y_lote(self):
        lote_alterno = Lote.objects.create(dato='0209')
        otra_variedad = Variedad.objects.create(dato='TIMCO')
        otra_impresion = VariedadImprime.objects.create(var_interno='00', dato='Red Seedless')
        sdp_alterno, sdp_otra_variedad, sdp_otra_impresion = [
            SDP.objects.create(dato=codigo, ubicacion=self.ubic_vicuna)
            for codigo in ('60251', '60252', '62237')
        ]
        for variedad, lote, impresion, sdp in (
            (self.variedad_uva, self.lote_uva, self.variedad_imp_uva, self.sdp_uva),
            (self.variedad_uva, self.lote_uva, otra_impresion, sdp_otra_impresion),
            (self.variedad_uva, lote_alterno, self.variedad_imp_uva, sdp_alterno),
            (otra_variedad, self.lote_uva, self.variedad_imp_uva, sdp_otra_variedad),
        ):
            Trazabilidad.objects.create(productor=self.productor_uva, variedad=variedad, lote=lote,
                                        variedad_imprime=impresion, sdp=sdp)
        opciones = reverse('ventana_uva_preview_options')
        ruta = reverse('ventana_uva_preview_png')
        base = {'productor': self.productor_uva.pk, 'variedad': self.variedad_uva.pk,
                'lote': self.lote_uva.pk, 'variedad_imprime': self.variedad_imp_uva.pk,
                'fecha_agricola': '0101', 'linea': '01'}
        for cambios, permitidos in (
            ({}, [self.sdp_uva.pk, sdp_otra_impresion.pk]),
            ({'lote': lote_alterno.pk}, [sdp_alterno.pk]),
            ({'variedad': otra_variedad.pk}, [sdp_otra_variedad.pk]),
        ):
            with self.subTest(cambios=cambios):
                opciones_origen = self.client.get(opciones, {**base, **cambios}).json()['opciones']
                self.assertEqual([opcion['id'] for opcion in opciones_origen['sdp']], permitidos)

        with patch('vistas.views.render_ventana_csharp', return_value=b'\x89PNG') as motor:
            respuesta = self.client.get(ruta, {**base, 'sdp': sdp_alterno.pk})
            self.assertContains(respuesta, 'El SdP seleccionado no corresponde', status_code=400)
            motor.assert_not_called()
            respuesta = self.client.get(ruta, {**base, 'sdp': sdp_otra_impresion.pk})
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(motor.call_args.args[0]['sdp'], sdp_otra_impresion.dato)

    def test_preview_citrico_returns_200_png(self):
        """Verifica que /vistas/ventana-citrico/preview.png retorne HTTP 200 con imagen PNG válida."""
        params = {
            'recibidor': self.recibidor_cit.pk,
            'packing': self.packing_cit.pk,
            'productor': self.productor_cit.pk,
            'variedad': self.variedad_cit.pk,
            'tipo_embalaje': self.tipo_emb_cit.pk,
            'calibre_sag': self.calibre_cit.pk,
            'cantidad_cajas': self.cant_cajas_cit.pk,
            'lote_txt': 'LOTE99',
            'fecha_agricola': '0215',
            'linea': '02',
        }
        url = reverse('ventana_citrico_preview_png')
        response = self.client.get(url, params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertTrue(response.content.startswith(b'\x89PNG'), "Debe comenzar con cabecera PNG")

    def test_ventana_citrico_exige_csg_y_csp_antes_de_generar(self):
        productor_sin_csg = productor_citrico.objects.create(dato='Sin CSG', CSG='  ')
        packing_sin_csp = packing_citrico.objects.create(packing='Sin CSP')
        packing_csp_cero = packing_citrico.objects.create(packing='CSP cero', csp=0)
        ruta = reverse('ventana_citrico_preview_png')
        parametros = {
            'productor': self.productor_cit.pk, 'packing': self.packing_cit.pk,
            'fecha_agricola': '0101', 'linea': '01', 'lote_txt': '0120',
        }
        casos = (
            ({'productor': ''}, 'CSG'),
            ({'productor': productor_sin_csg.pk}, 'CSG'),
            ({'packing': ''}, 'CSP'),
            ({'packing': packing_sin_csp.pk}, 'CSP'),
            ({'packing': packing_csp_cero.pk}, 'CSP'),
        )
        with patch('vistas.views.render_ventana_csharp', return_value=b'\x89PNG') as motor:
            for cambios, codigo in casos:
                with self.subTest(cambios=cambios):
                    respuesta = self.client.get(ruta, {**parametros, **cambios})
                    self.assertContains(respuesta, f'{codigo} registrado', status_code=400)
            motor.assert_not_called()

            productor_sin_csg.CSG = '001234'
            productor_sin_csg.save(update_fields=['CSG'])
            packing_sin_csp.csp = 3101432
            packing_sin_csp.save(update_fields=['csp'])
            respuesta = self.client.get(ruta, {
                **parametros, 'productor': productor_sin_csg.pk, 'packing': packing_sin_csp.pk,
            })
            self.assertEqual(respuesta.status_code, 200)
            datos = motor.call_args.args[0]
            self.assertEqual((datos['csg'], datos['csp']), ('001234', '3101432'))

    def test_options_endpoints_return_valid_json(self):
        """Verifica que los endpoints de opciones de preview para Uva y Cítricos retornen JSON válido."""
        url_uva = reverse('ventana_uva_preview_options')
        resp_uva = self.client.get(url_uva)
        self.assertEqual(resp_uva.status_code, 200)
        data_uva = resp_uva.json()
        self.assertIn('opciones', data_uva)
        self.assertIn('seleccion', data_uva)
        self.assertIn('recibidor', data_uva['opciones'])
        self.assertIn('packing', data_uva['opciones'])

        url_cit = reverse('ventana_citrico_preview_options')
        resp_cit = self.client.get(url_cit)
        self.assertEqual(resp_cit.status_code, 200)
        data_cit = resp_cit.json()
        self.assertIn('opciones', data_cit)
        self.assertIn('seleccion', data_cit)
        self.assertIn('recibidor', data_cit['opciones'])
        self.assertIn('productor', data_cit['opciones'])

    def test_ventana_citrico_excluye_datos_inactivos_y_rechaza_una_seleccion_anterior(self):
        retirados = {
            'recibidor': recibidor_citrico.objects.create(recibidor='Retirado', activo=False),
            'packing': packing_citrico.objects.create(packing='Retirado', activo=False),
            'productor': productor_citrico.objects.create(dato='Retirado', activo=False),
            'variedad': variedad_citrico.objects.create(variedad='Retirada', activo=False),
            'tipo_embalaje': tipo_embalaje_citrico.objects.create(tipo_embalaje='Retirado', activo=False),
            'calibre_sag': calibre_citrico.objects.create(dato='Retirado', activo=False),
            'cantidad_cajas': cantidad_cajas_citrico.objects.create(cantidad_cajas='Retirada', activo=False),
        }
        opciones = self.client.get(reverse('ventana_citrico_preview_options'), {
            campo: registro.pk for campo, registro in retirados.items()
        }).json()
        ruta_png = reverse('ventana_citrico_preview_png')
        with patch('vistas.views.render_ventana_csharp') as motor:
            for campo, registro in retirados.items():
                with self.subTest(campo=campo):
                    ids = [fila['id'] for fila in opciones['opciones'][campo]]
                    self.assertNotIn(registro.pk, ids)
                    self.assertIn(opciones['seleccion'][campo], ids)
                    respuesta = self.client.get(ruta_png, {
                        campo: registro.pk, 'fecha_agricola': '0101', 'linea': '01', 'lote_txt': '0204',
                    })
                    self.assertContains(respuesta, 'ya no está disponible', status_code=400)
            motor.assert_not_called()

        listado = self.client.get(reverse('pti_catalog_list_citrico'), {'model': 'recibidor_citrico'}).json()
        self.assertIn(retirados['recibidor'].pk, [fila['id'] for fila in listado['results']])

    # --------------------------------------------------------------------------
    # R3: Desactivación Lógica sin DELETE FROM
    # --------------------------------------------------------------------------
    def test_logical_deactivation_records_preserved(self):
        """Verifica que los registros marcados con activo=False se excluyan de selectores activos sin DELETE FROM."""
        # Estado inicial: Productor activo
        self.assertTrue(self.productor_uva.activo)
        activos_inicial = Productor.objects.filter(activo=True).count()
        total_inicial = Productor.objects.count()

        # Desactivación lógica (activo = False)
        self.productor_uva.activo = False
        self.productor_uva.save()

        # Comprobación: se excluye de las consultas activas
        activos_despues = Productor.objects.filter(activo=True).count()
        self.assertEqual(activos_despues, activos_inicial - 1)

        # Comprobación: el registro NO fue eliminado físicamente
        total_despues = Productor.objects.count()
        self.assertEqual(total_despues, total_inicial)
        self.assertTrue(Productor.objects.filter(pk=self.productor_uva.pk).exists())

    # --------------------------------------------------------------------------
    # R4: Exclusividad Comuna de Vicuña
    # --------------------------------------------------------------------------
    def test_vicuna_exclusive_in_ubicacion_viewset(self):
        """Verifica que UbicacionViewSet liste únicamente registros con comuna Vicuña."""
        view = UbicacionViewSet()
        qs = view.get_queryset()
        self.assertTrue(all(u.comuna.lower() == 'vicuña' for u in qs))
        self.assertIn(self.ubic_vicuna, qs)
        self.assertNotIn(self.ubic_copiapo, qs)

    def test_vicuna_exclusive_in_ubicaciones_para_all_models(self):
        """Verifica que ubicaciones_para retorne exclusivamente Vicuña para todos los modelos."""
        for model in (Productor, SDP, Packing):
            ubicaciones = ubicaciones_para(model)
            self.assertTrue(all(u.comuna.lower() == 'vicuña' for u in ubicaciones))
            self.assertIn(self.ubic_vicuna, ubicaciones)
            self.assertNotIn(self.ubic_copiapo, ubicaciones)

    def test_filtrar_catalogo_vicuna_handles_ubicacion_model_safely(self):
        """Verifica que filtrar_catalogo_vicuna sobre Ubicacion.objects.all() filtre por Vicuña sin FieldError."""
        qs = filtrar_catalogo_vicuna(Ubicacion.objects.all())
        self.assertIn(self.ubic_vicuna, qs)
        self.assertNotIn(self.ubic_copiapo, qs)

    # --------------------------------------------------------------------------
    # R5: Validación y Normalización GTIN a 14 Dígitos
    # --------------------------------------------------------------------------
    def test_gtin_normalization_to_14_digits_in_catalog(self):
        """Verifica que _valores_catalogo normalice cadenas numéricas < 14 a 14 dígitos con zfill(14)."""
        entry = CATALOG_REGISTRY['gtin']
        # 12 dígitos
        datos = {'gtin': '780877184022', 'plu': '4022'}
        valores = _valores_catalogo(entry, datos, creando=True)
        self.assertEqual(valores['gtin'], '00780877184022')
        self.assertEqual(len(valores['gtin']), 14)

        # 13 dígitos
        datos13 = {'gtin': '7808771840220', 'plu': '4022'}
        valores13 = _valores_catalogo(entry, datos13, creando=True)
        self.assertEqual(valores13['gtin'], '07808771840220')
        self.assertEqual(len(valores13['gtin']), 14)

        # 14 dígitos exactos
        datos14 = {'gtin': '17808771840220', 'plu': '4022'}
        valores14 = _valores_catalogo(entry, datos14, creando=True)
        self.assertEqual(valores14['gtin'], '17808771840220')

    def test_gtin_invalid_raises_validation_error(self):
        """Verifica que GTIN no numérico o de más de 14 dígitos lance ValidationError."""
        entry = CATALOG_REGISTRY['gtin']
        with self.assertRaises(ValidationError):
            _valores_catalogo(entry, {'gtin': '12345ABC'}, creando=True)

        with self.assertRaises(ValidationError):
            _valores_catalogo(entry, {'gtin': '123456789012345'}, creando=True)

    def test_preview_blocks_invalid_gtin_with_http_400(self):
        """Verifica que pti_preview_png retorne HTTP 400 ante GTIN no válido."""
        url = reverse('pti_preview_png')
        response = self.client.get(url, {'gtin': 'INVALID_GTIN', 'fecha_agricola': '0101', 'linea': '01'})
        self.assertEqual(response.status_code, 400)
        self.assertIn("GTIN", response.content.decode('utf-8'))

    def test_preview_conserva_codigo_k_y_calcula_voice_pick_con_gtin_original(self):
        productor = Productor.objects.create(dato='HUANCARA', CSG='106957', ubicacion=self.ubic_vicuna)
        impresion = VariedadImprime.objects.create(dato="Red Seedless 'Unknown Variety'", var_interno='00')
        params = {
            'productor': productor.pk, 'variedad_imprime': impresion.pk,
            'lote': '0505', 'fecha_agricola': '0118', 'linea': '01',
        }
        for codigo, barra, voice, es_gs1 in (
            ('1780877184023K', '1780877184023K', '6016', False),
            ('4061463959423', '04061463959423', '3402', True),
        ):
            with self.subTest(codigo=codigo):
                gtin = GTIN.objects.create(gtin=codigo)
                with patch('vistas.views.render_pti_csharp', return_value=b'\x89PNG_TEST') as render:
                    respuesta = self.client.get(reverse('pti_preview_png'), {**params, 'gtin': gtin.pk})
                self.assertEqual(respuesta.status_code, 200)
                datos = render.call_args.args[0]
                self.assertEqual((datos['gtin'], datos['voice_pick'], datos['es_gs1']), (barra, voice, es_gs1))
                gtin.refresh_from_db()
                self.assertEqual(gtin.gtin, codigo)

        valores = _valores_catalogo(CATALOG_REGISTRY['gtin'], {'gtin': '1780877184023K'})
        self.assertEqual(valores['gtin'], '1780877184023K')

    # --------------------------------------------------------------------------
    # R6: Validación Bloqueante de Fecha (4 dígitos) y Línea (2 caracteres)
    # --------------------------------------------------------------------------
    def test_blocking_date_validation_uva(self):
        """Verifica que ventana-uva/preview.png bloquee fechas con != 4 dígitos retornando HTTP 400."""
        url = reverse('ventana_uva_preview_png')
        for bad_date in ('123', '12345', 'abcd', ''):
            resp = self.client.get(url, {'fecha_agricola': bad_date, 'linea': '01'})
            self.assertEqual(resp.status_code, 400)
            self.assertIn("La fecha agrícola debe tener exactamente 4 dígitos.", resp.content.decode('utf-8'))

    def test_blocking_line_validation_uva(self):
        """Verifica que ventana-uva/preview.png bloquee líneas con != 2 caracteres retornando HTTP 400."""
        url = reverse('ventana_uva_preview_png')
        for bad_line in ('1', '123', ''):
            resp = self.client.get(url, {'fecha_agricola': '0101', 'linea': bad_line})
            self.assertEqual(resp.status_code, 400)
            self.assertIn("La línea debe tener exactamente 2 caracteres.", resp.content.decode('utf-8'))

    def test_blocking_date_validation_citrico(self):
        """Verifica que ventana-citrico/preview.png bloquee fechas con != 4 dígitos retornando HTTP 400."""
        url = reverse('ventana_citrico_preview_png')
        for bad_date in ('12', '12345', ''):
            resp = self.client.get(url, {'fecha_agricola': bad_date, 'linea': '01'})
            self.assertEqual(resp.status_code, 400)
            self.assertIn("La fecha agrícola debe tener exactamente 4 dígitos.", resp.content.decode('utf-8'))

    def test_blocking_line_validation_citrico(self):
        """Verifica que ventana-citrico/preview.png bloquee líneas con != 2 caracteres retornando HTTP 400."""
        url = reverse('ventana_citrico_preview_png')
        for bad_line in ('A', 'ABC', ''):
            resp = self.client.get(url, {'fecha_agricola': '0101', 'linea': bad_line})
            self.assertEqual(resp.status_code, 400)
            self.assertIn("La línea debe tener exactamente 2 caracteres.", resp.content.decode('utf-8'))

    # --------------------------------------------------------------------------
    # R7: Asociación Directa de Productor por ID (Sin Heurística Regex)
    # --------------------------------------------------------------------------
    def test_producer_direct_id_linking_without_regex(self):
        """Verifica que el productor se asocie únicamente por ID y que no se adivine con regex."""
        url = reverse('pti_preview_png')
        # Pasando una cadena de texto sin ID numérico existente
        params = {
            'productor': 'Maitencillo (CSG 106958)',
            'fecha_agricola': '0101',
            'linea': '01',
        }
        with patch('vistas.views.render_pti_csharp', return_value=b'\x89PNG_TEST') as mock_csharp:
            response = self.client.get(url, params)
            self.assertEqual(response.status_code, 200)
            # Como se eliminó la heurística regex, el productor no se resuelve mágicamente desde el texto
            call_data = mock_csharp.call_args.args[0]
            self.assertEqual(call_data['csg'], '')

        # Pasando el ID directo del productor
        params_id = {
            'productor': self.productor_uva.pk,
            'fecha_agricola': '0101',
            'linea': '01',
        }
        with patch('vistas.views.render_pti_csharp', return_value=b'\x89PNG_TEST') as mock_csharp_id:
            response_id = self.client.get(url, params_id)
            self.assertEqual(response_id.status_code, 200)
            call_data_id = mock_csharp_id.call_args.args[0]
            self.assertEqual(call_data_id['csg'], self.productor_uva.CSG)

    # --------------------------------------------------------------------------
    # R8: Timeout con Respaldo Silencioso a PIL
    # --------------------------------------------------------------------------
    def test_silent_fallback_on_timeout(self):
        """Verifica que ante un TimeoutExpired del motor C#, la vista haga fallback seguro a Pillow sin HTTP 500."""
        with patch('subprocess.run', side_effect=subprocess.TimeoutExpired(cmd='render', timeout=5.0)):
            res = render_pti_csharp({'gtin': '07808771800010'})
            self.assertIsNone(res, "render_pti_csharp debe retornar None en caso de timeout")

        with patch('vistas.views.render_pti_csharp', return_value=None):
            url = reverse('pti_preview_png')
            response = self.client.get(url, {'fecha_agricola': '0101', 'linea': '01'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'image/png')
            self.assertTrue(response.content.startswith(b'\x89PNG'))
