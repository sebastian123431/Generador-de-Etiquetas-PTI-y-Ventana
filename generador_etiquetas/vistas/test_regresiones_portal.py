from unittest.mock import patch

from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from etiquetasapp.models import (
    Calibre, Cantidad_Cajas, Color, GTIN, Lote, Packing, Peso, Productor, Recibidor, ReglaCodigoBolsa, SDP, Temporada,
    TipoEmbalaje, Trazabilidad, Ubicacion, Variedad, VariedadImprime, VariedadImprime_GTIN,
    VariedadVariedadImprime_variedad, packing_citrico, productor_citrico, recibidor_citrico,
)
from generador_etiquetas.asgi import application


class RegresionesPortalTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user('operador-regresiones'))

    def test_avisa_catalogo_y_publicacion_a_generadores_conectados(self):
        admin = get_user_model().objects.create_user('admin-notificaciones', is_staff=True)
        self.client.force_login(admin)

        def guardar_cambios():
            from uuid import uuid4

            with self.captureOnCommitCallbacks(execute=True):
                Peso.objects.create(dato='18 lb - 8,2 kg')
                respuesta = self.client.post(reverse('mensajes_administracion'), {
                    'publicacion': str(uuid4()), 'asunto': 'Turno de prueba', 'mensaje': 'Verifica el lote.',
                })
                self.assertEqual(respuesta.status_code, 302)

        async def comprobar():
            websocket = WebsocketCommunicator(application, '/ws/catalogo/notificacion/')
            conectado, _ = await websocket.connect()
            self.assertTrue(conectado)
            try:
                await sync_to_async(guardar_cambios)()
                evento = await websocket.receive_json_from()
                self.assertEqual(evento['tipo'], 'catalogo_actualizado')
                self.assertGreater(evento['revision'], 1)
                self.assertEqual(await websocket.receive_json_from(), {'tipo': 'mensajes_actualizados'})
            finally:
                await websocket.disconnect()

        async_to_sync(comprobar)()

    def test_quitar_enlace_resuelve_tipo_e_id_en_conjunto(self):
        variedad = Variedad.objects.create(dato='Variedad de prueba')
        impresion = VariedadImprime.objects.create(dato='Nombre de prueba', var_interno='11')
        gtin = GTIN.objects.create(gtin='17800000000001')
        enlace_variedad = VariedadVariedadImprime_variedad.objects.create(
            pk=101, variedad=variedad, variedad_imprime=impresion
        )
        enlace_gtin = VariedadImprime_GTIN.objects.create(pk=101, variedad_imprime=impresion, gtin=gtin)
        url = reverse('pti_link_delete')

        for datos in ({'id': 101}, {'id': 101, 'link': 'desconocido'},
                      {'id': 101.5, 'link': 'variedad_variedadimprime'}):
            self.assertEqual(self.client.post(url, datos, content_type='application/json').status_code, 400)
        self.assertTrue(VariedadVariedadImprime_variedad.objects.filter(pk=enlace_variedad.pk).exists())
        self.assertTrue(VariedadImprime_GTIN.objects.filter(pk=enlace_gtin.pk).exists())

        datos = {'id': enlace_gtin.pk, 'link': 'variedadimprime_gtin'}
        self.assertEqual(self.client.post(url, datos, content_type='application/json').status_code, 200)
        self.assertEqual(self.client.post(url, datos, content_type='application/json').status_code, 404)
        self.assertTrue(VariedadVariedadImprime_variedad.objects.filter(pk=enlace_variedad.pk).exists())
        self.assertFalse(VariedadImprime_GTIN.objects.filter(pk=enlace_gtin.pk).exists())

    def test_actualizar_un_packing_eliminado_devuelve_un_error_de_registro(self):
        response = self.client.post(reverse('pti_catalog_update'), {'model': 'packing', 'id': 9102},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.json()['ok'])

    def test_guardar_packing_sin_csp_y_completarlo_despues(self):
        datos = {'model': 'packing', 'dato': 'Packing de prueba', 'csp': ''}
        alta = self.client.post(reverse('pti_catalog_create'), datos, content_type='application/json')
        self.assertEqual(alta.status_code, 200)
        packing = Packing.objects.get(pk=alta.json()['id'])
        self.assertIsNone(packing.csp)
        datos.update(id=packing.pk, csp='107134')
        self.assertEqual(self.client.post(reverse('pti_catalog_update'), datos, content_type='application/json').status_code, 200)
        packing.refresh_from_db()
        self.assertEqual(packing.csp, 107134)
        datos['csp'] = 'código sin registrar'
        self.assertEqual(self.client.post(reverse('pti_catalog_update'), datos, content_type='application/json').status_code, 400)

    def test_packing_crea_o_reutiliza_ubicacion_desde_el_catalogo(self):
        ruta = reverse('pti_catalog_create')
        nueva = {'region': 'Coquimbo', 'provincia': 'Elqui', 'comuna': 'Vicuña', 'ggn': '04123', 'gln': '07654'}
        datos = {'model': 'packing', 'dato': 'Packing de prueba', 'csp': '123456', 'ubicacion_id': 'nueva'}
        error = self.client.post(ruta, {**datos, 'nueva_ubicacion': {**nueva, 'gln': 'sin código'}},
                                 content_type='application/json')
        self.assertEqual(error.status_code, 400)
        self.assertFalse(Ubicacion.objects.exists())
        alta = self.client.post(ruta, {**datos, 'nueva_ubicacion': nueva}, content_type='application/json')
        packing = Packing.objects.get(pk=alta.json()['id'])
        self.assertEqual((packing.ubicacion.ggn, packing.ubicacion.gln), ('04123', '07654'))
        segundo = self.client.post(ruta, {**datos, 'dato': 'Otro packing', 'ubicacion_id': packing.ubicacion_id},
                                   content_type='application/json')
        self.assertEqual(segundo.status_code, 200)
        api = self.client.get(reverse('packing-detail', args=[packing.pk])).json()
        self.assertEqual(api['ubicacion_detalle']['gln'], '07654')
        self.assertNotIn('localidad', api)
        self.assertNotIn('direccion', api)
        self.assertEqual(Ubicacion.objects.count(), 1)

    def test_editar_gtin_rechaza_duplicados_en_la_misma_modalidad(self):
        variable = GTIN.objects.create(gtin='17808771840220')
        otro = GTIN.objects.create(gtin='17808771840221')
        fijo = GTIN.objects.create(gtin=variable.gtin, peso_fijo=True)
        cambio = {'model': 'gtin', 'id': otro.pk, 'gtin': variable.gtin}
        respuesta = self.client.post(reverse('pti_catalog_update'), cambio, content_type='application/json')
        self.assertEqual(respuesta.status_code, 409)
        api = self.client.patch(reverse('gtin-detail', args=[otro.pk]), {'gtin': variable.gtin},
                                content_type='application/json')
        self.assertEqual(api.status_code, 400)
        otro.refresh_from_db()
        self.assertEqual(otro.gtin, '17808771840221')
        opciones = self.client.get(reverse('pti_link_options'), {'link': 'variedadimprime_gtin', 'side': 'right'}).json()
        textos = {item['id']: item['text'] for item in opciones['results']}
        self.assertIn('Peso variable', textos[variable.pk])
        self.assertIn('Peso fijo', textos[fijo.pk])

    def test_borrar_exige_confirmacion_actual_si_cambian_los_enlaces(self):
        gtin = GTIN.objects.create(gtin='17808771840220')
        embalaje = TipoEmbalaje.objects.create(dato='BZUNF')
        ReglaCodigoBolsa.objects.create(gtin=gtin, tipo_embalaje=embalaje, codigo='00123')
        ruta = reverse('pti_catalog_delete')
        datos = {'model': 'tipo_embalaje', 'id': embalaje.pk}
        impacto = self.client.get(ruta, datos).json()
        self.assertEqual(impacto['relaciones'], [{'nombre': 'código de bolsa por embalaje', 'cantidad': 1}])
        otro = GTIN.objects.create(gtin='17808771840221')
        ReglaCodigoBolsa.objects.create(gtin=otro, tipo_embalaje=embalaje, codigo='00456')
        anterior = self.client.post(ruta, {**datos, 'confirmacion': impacto['confirmacion']}, content_type='application/json')
        self.assertEqual(anterior.status_code, 409)
        self.assertEqual(ReglaCodigoBolsa.objects.count(), 2)
        nuevo = self.client.get(ruta, datos).json()
        confirmado = {**datos, 'confirmacion': nuevo['confirmacion']}
        self.assertEqual(self.client.post(ruta, confirmado, content_type='application/json').status_code, 200)
        self.assertEqual(self.client.post(ruta, confirmado, content_type='application/json').status_code, 404)
        self.assertFalse(ReglaCodigoBolsa.objects.exists())

    def test_variedad_imprime_admite_nombre_repetido_con_codigo_distinto(self):
        altas = []
        for codigo in ('11', '12', '11'):
            datos = {'model': 'variedad_imprime', 'dato': 'Nombre compartido', 'var_interno': codigo}
            respuesta = self.client.post(reverse('pti_catalog_create'), datos, content_type='application/json')
            self.assertEqual(respuesta.status_code, 200)
            altas.append(respuesta.json())
        self.assertNotEqual(altas[0]['id'], altas[1]['id'])
        self.assertEqual(altas[0]['id'], altas[2]['id'])
        self.assertFalse(altas[2]['created'])

    def test_catalogo_variedad_normaliza_mayusculas_al_agregar_y_editar(self):
        agregar = reverse('pti_catalog_create')
        editar = reverse('pti_catalog_update')
        datos = {'model': 'variedad', 'dato': ' maiten de prueba '}
        alta = self.client.post(agregar, datos, content_type='application/json').json()
        self.assertTrue(alta['created'])

        duplicada = self.client.post(agregar, {**datos, 'dato': 'Maiten de Prueba'}, content_type='application/json').json()
        self.assertEqual((duplicada['created'], duplicada['id']), (False, alta['id']))
        terreno = self.client.post(agregar, {**datos, 'dato': 'maiten de prueba terreno'}, content_type='application/json').json()
        self.assertTrue(terreno['created'])
        conflicto = self.client.post(editar, {**datos, 'id': terreno['id']}, content_type='application/json')
        self.assertEqual(conflicto.status_code, 409)

        cambio = {'model': 'variedad', 'id': alta['id'], 'dato': '  cariñena de prueba '}
        self.assertEqual(self.client.post(editar, cambio, content_type='application/json').status_code, 200)
        listado = self.client.get(reverse('pti_catalog_list'), {'model': 'variedad'}).json()['results']
        nombres = {fila['id']: fila['text'] for fila in listado}
        self.assertEqual(nombres[alta['id']], 'CARIÑENA DE PRUEBA')
        self.assertEqual(nombres[terreno['id']], 'MAITEN DE PRUEBA TERRENO')

    def test_api_variedad_rechaza_duplicados_sin_importar_mayusculas(self):
        listado = reverse('variedad-list')
        alta = self.client.post(listado, {'dato': 'uvas teñidas de prueba'}, content_type='application/json')
        self.assertEqual(alta.status_code, 201)
        self.assertEqual(alta.json()['dato'], 'UVAS TEÑIDAS DE PRUEBA')
        repetida = self.client.post(listado, {'dato': 'Uvas Teñidas de Prueba'}, content_type='application/json')
        self.assertEqual(repetida.status_code, 400)
        otro = Variedad.objects.create(dato='otra de prueba')
        detalle = reverse('variedad-detail', args=[otro.pk])
        conflicto = self.client.patch(detalle, {'dato': 'uvas teñidas de prueba'}, content_type='application/json')
        self.assertEqual(conflicto.status_code, 400)
        self.assertEqual(Variedad.objects.get(pk=otro.pk).dato, 'OTRA DE PRUEBA')

    def test_ventana_general_y_citrico_usan_sus_propios_recibidores(self):
        uva = Recibidor.objects.create(pk=901, dato='Recibidor Uva')
        citrico = recibidor_citrico.objects.create(pk=901, recibidor='Recibidor Cítrico')
        productor = productor_citrico.objects.create(dato='Productor Cítrico', CSG='119072')
        packing = packing_citrico.objects.create(packing='Packing Cítrico', csp=121224)
        imagen = b'\x89PNG'
        with patch('vistas.views.render_ventana_csharp', return_value=imagen) as motor:
            for ruta, recibidor, es_citrico in [
                ('ventana_preview_png', uva.dato, False),
                ('ventana_uva_preview_png', uva.dato, False),
                ('ventana_citrico_preview_png', citrico.recibidor, True),
            ]:
                with self.subTest(ruta=ruta):
                    parametros = {'recibidor': 901, 'fecha_agricola': '0101', 'linea': '01'}
                    if es_citrico:
                        parametros.update(productor=productor.pk, packing=packing.pk)
                    respuesta = self.client.get(reverse(ruta), parametros)
                    self.assertEqual(respuesta.status_code, 200)
                    self.assertEqual(respuesta['Content-Type'], 'image/png')
                    self.assertEqual(respuesta.content, imagen)
                    self.assertEqual(motor.call_args.args[0]['recibidor'], recibidor)
                    self.assertEqual(motor.call_args.kwargs['citrico'], es_citrico)
        pantalla = self.client.get(reverse('ventana_citrico'))
        self.assertContains(pantalla, 'data-action="origen"')
        self.assertNotContains(pantalla, '/vistas/pti/traza/options/')

    def test_recibidores_de_ventana_uva_respetan_el_orden_que_recibe_el_cliente(self):
        alfa = Recibidor.objects.create(dato='ALFA')
        zeta = Recibidor.objects.create(dato='ZETA')
        inactivo = Recibidor.objects.create(dato='INACTIVO', activo=False)
        opciones = reverse('ventana_uva_preview_options')
        self.assertEqual(self.client.get(opciones).json()['seleccion']['recibidor'], alfa.pk)

        orden = [zeta.pk, inactivo.pk, alfa.pk]
        respuesta = self.client.post(reverse('pti_catalog_reorder'), {
            'model': 'recibidor', 'ordered_ids': orden,
        }, content_type='application/json')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(self.client.get(reverse('orden_catalogos_sync')).json()['recibidor'], orden)

        datos = self.client.get(opciones).json()
        self.assertEqual([fila['id'] for fila in datos['opciones']['recibidor']], [zeta.pk, alfa.pk])
        self.assertEqual(datos['seleccion']['recibidor'], zeta.pk)
        datos = self.client.get(opciones, {'recibidor': alfa.pk}).json()
        self.assertEqual(datos['seleccion']['recibidor'], alfa.pk)

    def test_vistas_comparten_el_orden_de_origen_y_respetan_el_orden_manual(self):
        origen = Ubicacion.objects.create(comuna='Vicuña')
        productor = Productor.objects.create(dato='HUANCARA', CSG='106957', ubicacion=origen)
        sdp = SDP.objects.create(dato='60250', ubicacion=origen)
        impresion = VariedadImprime.objects.create(dato='Arrafifteen - Arra15', var_interno='11')
        publica = reverse('orden_catalogos_sync')
        variedades = []
        for nombre, codigo_lote in (
            ('GREAT GREEN', '1415'), ('SUGRAFIFTYFOUR (APPLAUSE)', '0101'), ('ARRA 15', '0108'),
        ):
            variedad = Variedad.objects.create(dato=nombre)
            variedades.append(variedad.pk)
            Trazabilidad.objects.create(productor=productor, variedad=variedad, lote=Lote.objects.create(dato=codigo_lote),
                                        variedad_imprime=impresion, sdp=sdp)

        esperado = list(reversed(variedades))
        clave_origen = f'variedad:{productor.pk}'
        self.assertEqual(self.client.get(publica).json()[clave_origen], esperado)
        for vista in ('ventana_uva_preview_options', 'pti_preview_options'):
            datos = self.client.get(reverse(vista), {'productor': productor.pk}).json()
            self.assertEqual([opcion['id'] for opcion in datos['opciones']['variedad']], esperado)

        self.assertEqual(self.client.post(reverse('pti_catalog_reorder'), {
            'model': 'variedad', 'ordered_ids': variedades,
        }, content_type='application/json').status_code, 200)
        self.assertNotIn(clave_origen, self.client.get(publica).json())
        for vista in ('ventana_uva_preview_options', 'pti_preview_options'):
            datos = self.client.get(reverse(vista), {'productor': productor.pk}).json()
            self.assertEqual([opcion['id'] for opcion in datos['opciones']['variedad']], variedades)

    def test_vistas_de_ventana_filtran_los_catalogos_publicados_sin_cambiar_el_orden(self):
        calibre_a = Calibre.objects.create(dato='A')
        calibre_primero = Calibre.objects.create(dato='XXXJ')
        cajas = Cantidad_Cajas.objects.create(cantidad='80')
        Cantidad_Cajas.objects.create(cantidad='75', activo=False)
        fijo = TipoEmbalaje.objects.create(dato='CL15', peso_fijo=True)
        variable = TipoEmbalaje.objects.create(dato='BP')
        primero, _ = recibidor_citrico.objects.get_or_create(recibidor='SUN PACIFIC')
        segundo, _ = recibidor_citrico.objects.get_or_create(recibidor='HALO')
        publicados = self.client.get(reverse('orden_catalogos_sync')).json()

        ruta = reverse('ventana_uva_preview_options')
        uva = self.client.get(ruta).json()['opciones']
        self.assertEqual(publicados['calibre'], [calibre_primero.pk, calibre_a.pk])
        self.assertEqual([fila['id'] for fila in uva['calibre_sag']], publicados['calibre'])
        self.assertEqual([fila['id'] for fila in uva['cantidad_cajas']], [cajas.pk])
        self.assertEqual([fila['id'] for fila in uva['tipo_embalaje']], [variable.pk])
        fijo_web = self.client.get(ruta, {'es_peso_fijo': '1', 'tipo_embalaje': variable.pk}).json()
        self.assertEqual(fijo_web['seleccion']['tipo_embalaje'], fijo.pk)

        citrico = self.client.get(reverse('ventana_citrico_preview_options')).json()['opciones']
        self.assertEqual(publicados['recibidor_citrico'][:2], [primero.pk, segundo.pk])
        self.assertEqual([fila['id'] for fila in citrico['recibidor']], publicados['recibidor_citrico'])

    @override_settings(VENTANA_RENDERER_EXE='motor-ventana-no-existe.exe')
    def test_ventana_avisa_si_el_motor_csharp_no_esta_disponible(self):
        productor = productor_citrico.objects.create(dato='Productor Cítrico', CSG='119072')
        packing = packing_citrico.objects.create(packing='Packing Cítrico', csp=121224)
        parametros = {'fecha_agricola': '0101', 'linea': '01'}
        for ruta in ('ventana_uva_preview_png', 'ventana_citrico_preview_png'):
            with self.subTest(ruta=ruta):
                seleccion = {**parametros, 'productor': productor.pk, 'packing': packing.pk} if ruta == 'ventana_citrico_preview_png' else parametros
                respuesta = self.client.get(reverse(ruta), seleccion)
                self.assertContains(respuesta, 'El motor C# de Ventana no está disponible.', status_code=503)

    def test_contexto_de_sincronizacion_sigue_temporada_activa(self):
        self.client.force_login(get_user_model().objects.create_user('operador-temporadas', is_staff=True))
        contexto = reverse('contexto_catalogo')
        guardar = reverse('guardar_temporada')
        antes = Client().get(contexto).json()
        datos = {'nombre': 'Temporada edición', 'anio_inicio': 2027, 'anio_fin': 2028, 'activa': 'true'}
        self.assertEqual(self.client.post(guardar, datos).status_code, 302)
        actual = Client().get(contexto).json()
        self.assertEqual(actual['temporada_inicio'], 2027)
        self.assertGreater(actual['revision'], antes['revision'])
        self.client.post(guardar, {**datos, 'anio_inicio': 2101, 'anio_fin': 2102})
        self.assertEqual(Temporada.objects.get(activa=True).anio_inicio, 2027)
        self.client.post(guardar, {**datos, 'activa': 'false'})
        self.assertEqual(Client().get(contexto).json()['temporada_inicio'], 2027)

    def test_sdp_nuevo_y_color_solo_se_resuelven_en_la_relacion_de_vicuna(self):
        vicuna = Ubicacion.objects.create(region='Coquimbo', provincia='Elqui', comuna='VICUÑA')
        otro = Ubicacion.objects.create(region='Atacama', provincia='Copiapó', comuna='Copiapó')
        productor = Productor.objects.create(dato='Productor Vicuña', CSG='119072', ubicacion=vicuna)
        Productor.objects.create(dato='Productor fuera de comuna', ubicacion=otro)
        variedad = Variedad.objects.create(dato='Variedad prueba')
        lote = Lote.objects.create(dato='0102')
        impresion = VariedadImprime.objects.create(dato='Impresión prueba', var_interno='11')
        gtin = GTIN.objects.create(gtin='17700000000001')
        VariedadVariedadImprime_variedad.objects.create(variedad=variedad, variedad_imprime=impresion)
        VariedadImprime_GTIN.objects.create(variedad_imprime=impresion, gtin=gtin)
        anterior = SDP.objects.create(dato='10001', ubicacion=vicuna)
        nuevo = SDP.objects.create(dato='10002', ubicacion=vicuna)
        SDP.objects.create(dato='10003', ubicacion=otro)
        ajeno = Color.objects.create(nombre='Color anterior')
        elegido = Color.objects.create(nombre='Color del nuevo SdP')
        filtros = {'productor_id': productor.pk, 'variedad_id': variedad.pk, 'lote_id': lote.pk,
                   'variedad_imprime_id': impresion.pk}
        Trazabilidad.objects.create(**filtros, sdp=anterior, color=ajeno)
        sugerencias = self.client.get(reverse('pti_traza_suggest'), filtros).json()
        self.assertEqual([o['id'] for o in sugerencias['sdps']], [anterior.pk, nuevo.pk])
        ruta = reverse('pti_traza_add')
        datos = {**filtros, 'sdp_id': nuevo.pk}
        self.assertEqual(self.client.post(ruta, datos, content_type='application/json').status_code, 400)
        datos['color_id'] = elegido.pk
        self.assertEqual(self.client.post(ruta, datos, content_type='application/json').status_code, 200)
        opciones = self.client.get(reverse('pti_preview_options'), {'sdp': nuevo.pk}).json()
        self.assertEqual([o['id'] for o in opciones['opciones']['productor']], [productor.pk])
        self.assertEqual(opciones['seleccion']['sdp'], nuevo.pk)
        self.assertEqual(opciones['seleccion']['color'], elegido.pk)

        Trazabilidad.objects.create(**filtros, sdp=anterior, color=None)
        api = reverse('trazabilidad-list')
        registros = Client().get(api).json()
        self.assertEqual(len(registros), 3)
        self.assertIn(None, [registro['color'] for registro in registros])
        sin_color = {
            'productor': productor.pk, 'variedad': variedad.pk, 'lote': lote.pk,
            'variedad_imprime': impresion.pk, 'sdp': nuevo.pk,
        }
        error = self.client.post(api, sin_color, content_type='application/json')
        self.assertEqual(error.status_code, 400)
        self.assertIn('color', error.json())

    def test_api_conserva_lectura_sin_sesion_y_exige_autenticacion_para_escribir(self):
        gtin = GTIN.objects.create(gtin='17800000000001')
        anonimo = Client()
        lista = reverse('gtin-list')
        detalle = reverse('gtin-detail', args=[gtin.pk])
        self.assertEqual(anonimo.get(lista).status_code, 200)
        self.assertEqual(anonimo.post(lista, {'gtin': '17800000000002'}, content_type='application/json').status_code, 403)
        self.assertEqual(anonimo.patch(detalle, {'plu': '4022'}, content_type='application/json').status_code, 403)
        self.assertEqual(anonimo.delete(detalle).status_code, 403)
        self.assertEqual(self.client.patch(detalle, {'plu': '4022'}, content_type='application/json').status_code, 200)
        gtin.refresh_from_db()
        self.assertEqual(gtin.plu, '4022')

    def test_orden_voice_pick_y_orden_manual_coinciden_en_catalogo_y_vista_previa(self):
        pesos = ['18 lb - 8,2 kg', '20 lb - 9,1 kg', '16 lb - 7,3 kg', '4,5 kg', '5 kg']
        for dato in reversed(pesos + ['22 lb']):
            Peso.objects.create(dato=dato)
        lista = reverse('pti_catalog_list')
        opciones = reverse('pti_preview_options')
        resultados = self.client.get(lista, {'model': 'peso'}).json()['results']
        self.assertEqual([dato['text'] for dato in resultados], pesos + ['22 lb'])
        self.assertEqual(
            [dato['texto'] for dato in self.client.get(opciones).json()['opciones']['peso']], pesos + ['22 lb']
        )
        nuevo_orden = [dato['id'] for dato in reversed(resultados)]
        revision = Client().get(reverse('contexto_catalogo')).json()['revision']
        respuesta = self.client.post(reverse('pti_catalog_reorder'), {'model': 'peso', 'ordered_ids': nuevo_orden},
                                      content_type='application/json')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            [dato['id'] for dato in self.client.get(opciones).json()['opciones']['peso']], nuevo_orden
        )
        self.assertEqual(Client().get(reverse('orden_catalogos_sync')).json()['peso'], nuevo_orden)
        self.assertGreater(Client().get(reverse('contexto_catalogo')).json()['revision'], revision)
