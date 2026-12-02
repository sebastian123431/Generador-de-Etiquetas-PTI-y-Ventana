import asyncio
import io
import sys
from unittest import skipIf, skipUnless

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from PIL import Image

from etiquetasapp.models import (
    Calibre, Cantidad_Cajas, CategoriaSAG, Color, GTIN, Lote, Packing, Peso, Productor, Recibidor,
    ReglaCodigoBolsa, SDP, Temporada,
    TipoEmbalaje, Trazabilidad, Ubicacion, Variedad, VariedadImprime, VariedadImprime_GTIN,
    VariedadVariedadImprime_variedad,
    calibre_citrico, cantidad_cajas_citrico, packing_citrico, productor_citrico, recibidor_citrico,
    tipo_embalaje_citrico, variedad_citrico,
)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@skipIf(sync_playwright is None, 'Instala requirements-test.txt para ejecutar la prueba en Chrome.')
class ModalCatalogoBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        if sys.platform == 'win32':
            politica = asyncio.get_event_loop_policy()
            self.addCleanup(asyncio.set_event_loop_policy, politica)
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        self.client.force_login(get_user_model().objects.create_user('operador-prueba-navegador'))

    @skipUnless(sys.platform == 'win32', 'El motor de Ventana se ejecuta en Windows.')
    def test_previsualiza_y_descarga_ambas_ventanas_con_el_motor_csharp(self):
        vicuna = Ubicacion.objects.create(region='Coquimbo', provincia='Elqui', comuna='Vicuña')
        Packing.objects.create(dato='Packing Uva', csp=107134, ubicacion=vicuna)
        productor = Productor.objects.create(dato='Productor Uva', CSG='119072', ubicacion=vicuna)
        Recibidor.objects.create(dato='Recibidor Uva')
        Calibre.objects.create(dato='XXJ')
        Cantidad_Cajas.objects.create(cantidad='120')
        TipoEmbalaje.objects.create(dato='CLAMSHELL')
        variedad = Variedad.objects.create(dato='APPLAUSE')
        impresion = VariedadImprime.objects.create(dato='Sugrafiftyfour - Applause™', var_interno='53')
        color = Color.objects.create(nombre='Verde')
        lote_con_sdp = Lote.objects.create(dato='0102')
        lote_sin_sdp = Lote.objects.create(dato='0301')
        sdp_valido = SDP.objects.create(dato='49510', ubicacion=vicuna)
        for lote, sdp in ((lote_con_sdp, sdp_valido), (lote_sin_sdp, SDP.objects.create(dato=''))):
            Trazabilidad.objects.create(productor=productor, variedad=variedad, lote=lote,
                                        variedad_imprime=impresion, color=color, sdp=sdp)
        packing_con_csp = packing_citrico.objects.create(packing='Packing Cítrico', csp=789012)
        packing_sin_csp = packing_citrico.objects.create(packing='Packing pendiente de CSP')
        productor_citrico.objects.create(dato='Productor Cítrico', CSG='123456')
        recibidor_citrico.objects.create(recibidor='Recibidor Cítrico')
        calibre_citrico.objects.create(dato='113')
        cantidad_cajas_citrico.objects.create(cantidad_cajas='60')
        tipo_embalaje_citrico.objects.create(tipo_embalaje='BOLSA')
        variedad_citrico.objects.create(variedad='LIMÓN', numero_interno='17')

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome')
            try:
                contexto = browser.new_context()
                contexto.add_cookies([{
                    'name': 'sessionid', 'value': self.client.cookies['sessionid'].value,
                    'url': self.live_server_url,
                }])
                pagina = contexto.new_page()
                for tipo, altura_tabla in [('uva', 202), ('citrico', 212)]:
                    with self.subTest(tipo=tipo):
                        pagina.goto(f'{self.live_server_url}/vistas/ventana-{tipo}/', wait_until='domcontentloaded')
                        pagina.locator('#btnOpenVentanaPreviewModal').click()
                        modal = pagina.locator('#ventanaPreviewModal')
                        expect(modal.locator('[name="recibidor"]')).to_contain_text(
                            'Recibidor Cítrico' if tipo == 'citrico' else 'Recibidor Uva'
                        )
                        modal.get_by_label('Fecha Agrícola').fill('0405')
                        modal.get_by_label('Línea').fill('01')
                        generar = modal.get_by_role('button', name='Generar vista previa')
                        if tipo == 'uva':
                            lote = modal.get_by_label('Lote', exact=True)
                            sdp = modal.get_by_label('SDP', exact=True)
                            lote.select_option(str(lote_sin_sdp.pk))
                            expect(sdp).to_have_value('')
                            expect(modal.locator('#ventanaPreviewEstado')).to_contain_text('sin esa fila')
                            with pagina.expect_response('**/preview.png?*') as sin_sdp:
                                generar.click()
                            self.assertEqual(sin_sdp.value.status, 200)
                            with Image.open(io.BytesIO(sin_sdp.value.body())) as imagen:
                                self.assertEqual(imagen.getpixel((400, 352)), (255, 255, 255, 255))
                            lote.select_option(str(lote_con_sdp.pk))
                            expect(sdp).to_have_value(str(sdp_valido.pk))
                        else:
                            modal.get_by_label('Lote', exact=True).fill('0204')
                            packing = modal.get_by_label('Packing', exact=True)
                            packing.select_option(str(packing_sin_csp.pk))
                            expect(generar).to_be_enabled()
                            with pagina.expect_response('**/preview.png?*') as rechazada:
                                generar.click()
                            self.assertEqual(rechazada.value.status, 400)
                            expect(modal.locator('#ventanaPreviewEstado')).to_contain_text('con CSP registrado')
                            expect(modal.get_by_alt_text('Vista previa de la etiqueta')).to_be_hidden()
                            packing.select_option(str(packing_con_csp.pk))
                        expect(generar).to_be_enabled()
                        with pagina.expect_response('**/preview.png?*') as peticion:
                            generar.click()
                        respuesta = peticion.value
                        self.assertEqual(respuesta.status, 200)
                        self.assertEqual(respuesta.headers['content-type'], 'image/png')
                        png = respuesta.body()
                        with Image.open(io.BytesIO(png)) as imagen:
                            self.assertEqual(imagen.size, (1600, 800))
                            self.assertEqual(imagen.getpixel((400, altura_tabla)), (0, 0, 0, 255))
                            if tipo == 'uva':
                                self.assertEqual(imagen.getpixel((400, 352)), (0, 0, 0, 255))
                        expect(modal.get_by_alt_text('Vista previa de la etiqueta')).to_be_visible()
                        with pagina.expect_download() as descarga:
                            modal.get_by_role('link', name='Descargar PNG').click()
                        self.assertEqual(descarga.value.path().read_bytes(), png)
            finally:
                browser.close()

    def test_respuesta_anterior_no_sobrescribe_el_registro_seleccionado(self):
        primero, anterior, elegido = [
            GTIN.objects.create(gtin=f'1780000000000{i}', plu=f'100{i}') for i in range(1, 4)
        ]
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome')
            try:
                contexto = browser.new_context(ignore_https_errors=True)
                contexto.add_cookies([{
                    'name': 'sessionid',
                    'value': self.client.cookies['sessionid'].value,
                    'url': self.live_server_url,
                }])
                pagina = contexto.new_page()
                pagina.goto(self.live_server_url + '/vistas/pti/', wait_until='domcontentloaded')
                pagina.locator('[data-action="order"]').click()
                pagina.locator(f'#explorerTableBody [data-edit-id="{primero.pk}"]').click()
                registro = pagina.locator('#catalogPick')
                gtin = pagina.locator('[data-field="gtin"]')
                guardar = pagina.locator('#catalogSubmit')
                expect(gtin).to_have_value(primero.gtin)

                demoradas = []
                ruta_anterior = f'**/catalog/get/?model=gtin&id={anterior.pk}'
                pagina.route(ruta_anterior, lambda ruta: demoradas.append(ruta))
                with pagina.expect_request(ruta_anterior):
                    registro.select_option(str(anterior.pk))
                expect(guardar).to_be_disabled()
                registro.select_option(str(elegido.pk))
                expect(gtin).to_have_value(elegido.gtin)
                self.assertTrue(demoradas)
                for ruta in demoradas:
                    ruta.fulfill(json={'obj': {'gtin': anterior.gtin, 'plu': anterior.plu}})
                expect(registro).to_have_value(str(elegido.pk))
                expect(gtin).to_have_value(elegido.gtin)

                pagina.locator('[data-field="plu"]').fill('4022')
                with pagina.expect_response('**/catalog/update/') as guardado:
                    guardar.click()
                self.assertEqual(guardado.value.status, 200)
            finally:
                browser.close()

        elegido.refresh_from_db()
        anterior.refresh_from_db()
        self.assertEqual((elegido.gtin, elegido.plu), ('17800000000003', '4022'))
        self.assertEqual((anterior.gtin, anterior.plu), ('17800000000002', '1002'))

    def test_enlaza_datos_de_pti_y_separa_los_catalogos_de_citrico(self):
        vicuna = Ubicacion.objects.create(region='Coquimbo', provincia='Elqui', comuna='Vicuña')
        productor = Productor.objects.create(dato='Productor de prueba', ubicacion=vicuna)
        variedad = Variedad.objects.create(dato='Variedad de prueba')
        lote = Lote.objects.create(dato='0102')
        impresion = VariedadImprime.objects.create(dato='Impresión de prueba', var_interno='11')
        sdp = SDP.objects.create(dato='10001', ubicacion=vicuna)
        color = Color.objects.create(nombre='Verde')
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome')
            try:
                contexto = browser.new_context()
                contexto.add_cookies([{
                    'name': 'sessionid',
                    'value': self.client.cookies['sessionid'].value,
                    'url': self.live_server_url,
                }])
                pagina = contexto.new_page()
                pagina.goto(self.live_server_url + '/vistas/pti/', wait_until='domcontentloaded')
                pagina.locator('[data-action="link"]').click()
                pagina.locator('#linkType').select_option('trazabilidad')
                boton = pagina.locator('#linkAdd')
                expect(boton).to_be_disabled()
                for etiqueta, registro in [('Productor', productor), ('Variedad', variedad), ('Lote', lote),
                                            ('Variedad Imprime', impresion), ('SdP', sdp), ('Color', color)]:
                    pagina.locator('#linkModal').get_by_label(etiqueta, exact=True).filter(visible=True).select_option(str(registro.pk))
                expect(boton).to_be_enabled()
                with pagina.expect_response('**/traza/add/') as guardado:
                    boton.click()
                self.assertEqual(guardado.value.status, 200)

                pagina.goto(self.live_server_url + '/vistas/ventana-citrico/', wait_until='domcontentloaded')
                pagina.locator('[data-action="origen"]').click()
                opciones = pagina.locator('#catalogModel option').evaluate_all(
                    'opciones => opciones.filter(opcion => !opcion.hidden).map(opcion => opcion.value)'
                )
                self.assertCountEqual(opciones, ['productor_citrico', 'variedad_citrico', 'packing_citrico'])
            finally:
                browser.close()

        self.assertTrue(Trazabilidad.objects.filter(productor=productor, sdp=sdp, color=color).exists())

    def test_trazabilidad_muestra_enlaces_guardados_sin_elegir_una_combinacion(self):
        vicuna = Ubicacion.objects.create(comuna='Vicuña')
        fuera = Ubicacion.objects.create(comuna='Copiapó')
        productor = Productor.objects.create(dato='EL TAMBITO', ubicacion=vicuna)
        otro_productor = Productor.objects.create(dato='OTRO PRODUCTOR', ubicacion=vicuna)
        productor_fuera = Productor.objects.create(dato='PRODUCTOR FUERA', ubicacion=fuera)
        variedad = Variedad.objects.create(dato='APPLAUSE')
        no_enlazada = Variedad.objects.create(dato='ALLISON')
        lote = Lote.objects.create(dato='0102')
        impresion = VariedadImprime.objects.create(dato='Sugrafiftyfour - Applause™', var_interno='53')
        sdp = SDP.objects.create(dato='49510', ubicacion=vicuna)
        sdp_fuera = SDP.objects.create(dato='49511', ubicacion=fuera)
        color = Color.objects.create(nombre='Verde')
        for productor_origen, codigo in [(productor, sdp), (otro_productor, sdp), (productor_fuera, sdp_fuera)]:
            Trazabilidad.objects.create(productor=productor_origen, variedad=variedad, lote=lote,
                                        variedad_imprime=impresion, sdp=codigo, color=color)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome')
            try:
                contexto = browser.new_context()
                contexto.add_cookies([{
                    'name': 'sessionid', 'value': self.client.cookies['sessionid'].value,
                    'url': self.live_server_url,
                }])
                pagina = contexto.new_page()
                for pantalla, selector_modal, selector_tabla in [
                    ('pti', '#linkModal', '#linkTable'), ('ventana-uva', '#trazaModal', '#trazaTable'),
                ]:
                    with self.subTest(pantalla=pantalla):
                        pagina.goto(f'{self.live_server_url}/vistas/{pantalla}/', wait_until='domcontentloaded')
                        pagina.locator('[data-action="link"]').click()
                        if pantalla == 'pti':
                            pagina.locator('#linkType').select_option('trazabilidad')
                        modal = pagina.locator(selector_modal)
                        tabla = pagina.locator(selector_tabla)
                        filas = tabla.get_by_role('button', name='Quitar')
                        expect(filas).to_have_count(2)
                        expect(tabla).to_contain_text('EL TAMBITO')
                        expect(tabla).not_to_contain_text('PRODUCTOR FUERA')
                        expect(modal.get_by_role('button', name='Agregar enlace')).to_be_disabled()
                        for etiqueta in ('Productor', 'Variedad', 'Lote', 'Variedad Imprime'):
                            expect(modal.get_by_label(etiqueta, exact=True).filter(visible=True)).to_have_value('')
                        modal.get_by_label('Productor', exact=True).select_option(str(productor.pk))
                        expect(filas).to_have_count(1)
                        expect(tabla).to_contain_text('49510')
                        modal.get_by_label('Variedad', exact=True).select_option(str(no_enlazada.pk))
                        expect(tabla).to_contain_text('No hay enlaces para estos filtros')
                        modal.get_by_role('button', name='Limpiar filtros').click()
                        expect(filas).to_have_count(2)
            finally:
                browser.close()

    def test_manual_pti_permite_buscar_casos_y_seguir_a_la_practica(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome')
            try:
                contexto = browser.new_context(viewport={'width': 390, 'height': 844})
                contexto.add_cookies([{
                    'name': 'sessionid', 'value': self.client.cookies['sessionid'].value,
                    'url': self.live_server_url,
                }])
                pagina = contexto.new_page()
                pagina.goto(self.live_server_url + '/vistas/pti/', wait_until='domcontentloaded')
                pagina.locator('#portalHelpTrigger').click()
                pagina.get_by_role('button', name='Preparar una etiqueta PTI').click()
                preparar = pagina.locator('#sec-preparar-pti')
                expect(preparar.locator('[data-manual-case]')).to_have_count(6)
                expect(preparar.get_by_role('heading', name='Casos de uso de PTI')).to_be_visible()
                primer_caso = preparar.locator('details').filter(has_text='Generar la primera PTI del turno')
                primer_caso.locator('summary').click()
                expect(primer_caso).to_contain_text('En el escritorio')
                expect(primer_caso).to_contain_text('Generar PTI 80x65')
                expect(primer_caso).to_contain_text('Generar vista previa')
                pagina.locator('#manualSearchInput').fill('dos sdp del mismo lote')
                caso_sdp = preparar.locator('details').filter(has_text='Elegir entre dos SdP del mismo lote')
                expect(caso_sdp.get_by_text('62233')).to_be_visible()
                pagina.locator('#manualSearchClear').click()
                expect(caso_sdp.get_by_text('62233')).to_be_hidden()
                preparar.get_by_role('button', name='Practicar en el simulador').click()
                expect(pagina.locator('#manual-tab-simulador')).to_have_attribute('aria-selected', 'true')
                expect(pagina.locator('#simFecha')).to_have_value('0119')
            finally:
                browser.close()

    def test_gestiona_una_excepcion_desde_enlazar_datos(self):
        gtin = GTIN.objects.create(gtin='17808771840562', plu='4056', cod_bolsa='7808771840565')
        gtin_fijo = GTIN.objects.create(gtin=gtin.gtin, peso_fijo=True)
        embalaje = TipoEmbalaje.objects.create(dato='BZUNF')
        embalaje_habitual = TipoEmbalaje.objects.create(dato='BP')
        embalaje_fijo = TipoEmbalaje.objects.create(dato='CL38WE', peso_fijo=True)
        ReglaCodigoBolsa.objects.create(gtin=gtin_fijo, tipo_embalaje=embalaje_fijo, codigo='0001234567890')
        variedad = VariedadImprime.objects.create(var_interno='31', dato='IFG Sixteen - Sweet Favors™')
        enlace = VariedadImprime_GTIN.objects.create(gtin=gtin, variedad_imprime=variedad)
        Temporada.objects.create(nombre='2026/2027', anio_inicio=2026, anio_fin=2027, activa=True)
        origen = Ubicacion.objects.create(region='Coquimbo', provincia='Elqui', comuna='Vicuña')
        productor = Productor.objects.create(dato='SANTA BERNARDITA', CSG='106955', ubicacion=origen)
        variedad_huerto = Variedad.objects.create(dato='SWEET FAVORS')
        lote = Lote.objects.create(dato='6667')
        sdp = SDP.objects.create(dato='60242', ubicacion=origen)
        color = Color.objects.create(nombre='Table Grapes, Green Seedless')
        VariedadVariedadImprime_variedad.objects.create(variedad=variedad_huerto, variedad_imprime=variedad)
        Trazabilidad.objects.create(
            productor=productor, variedad=variedad_huerto, lote=lote, sdp=sdp, color=color, variedad_imprime=variedad,
        )
        datos_vista = {
            'catalogo': '1', 'fecha_agricola': '0119', 'linea': '01', 'productor': productor.pk,
            'variedad': variedad_huerto.pk, 'lote': lote.pk, 'sdp': sdp.pk, 'color': color.pk,
            'variedad_imprime': variedad.pk, 'gtin': gtin.pk,
            'packing': Packing.objects.create(dato='P. Huancara', csp=107134, ubicacion=origen).pk,
            'peso': Peso.objects.create(dato='16 LB').pk,
            'calibre_sag': Calibre.objects.create(dato='XXJ').pk,
            'cat_sag': CategoriaSAG.objects.create(nombre='Cat 1').pk,
        }

        def codigo_en_vista(pagina, tipo_embalaje, codigo, fuente):
            respuesta = pagina.request.get(
                self.live_server_url + '/vistas/pti/preview.png', params={**datos_vista, 'tipo_embalaje': tipo_embalaje.pk},
            )
            self.assertEqual(respuesta.status, 200)
            self.assertEqual(respuesta.headers['x-pti-codigo-bolsa'], codigo)
            self.assertEqual(respuesta.headers['x-pti-origen-bolsa'], fuente)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome')
            try:
                contexto = browser.new_context()
                contexto.add_cookies([{
                    'name': 'sessionid',
                    'value': self.client.cookies['sessionid'].value,
                    'url': self.live_server_url,
                }])
                pagina = contexto.new_page()
                pagina.goto(self.live_server_url + '/vistas/pti/', wait_until='domcontentloaded')
                pagina.locator('[data-action="order"]').click()
                pagina.locator(f'#explorerTableBody [data-edit-id="{gtin.pk}"]').click()
                modal = pagina.locator('#catalogModal')
                expect(modal.get_by_label('GTIN', exact=True)).to_have_value(gtin.gtin)
                expect(modal.get_by_label('PLU (4 dígitos)', exact=True)).to_have_value('4056')
                expect(modal.get_by_label('Código de bolsa habitual', exact=True)).to_have_value('7808771840565')
                expect(modal.get_by_role('button', name='Guardar GTIN', exact=True)).to_be_enabled()
                expect(modal.locator('#bolsaReglas')).to_have_count(0)
                pagina.locator('#catalogModal button[data-bs-dismiss="modal"]').last.click()

                pagina.locator('[data-action="link"]').click()
                pagina.locator('#linkType').select_option('codigos_bolsa')
                panel = pagina.locator('#linkModal #bolsaReglas')
                expect(panel).to_be_visible()
                filtro = pagina.locator('#bolsaLinkGtin')
                filas = panel.locator('tbody')
                expect(filtro).to_have_value('')
                expect(filas).to_contain_text('0001234567890')
                filtro.select_option(str(gtin.pk))
                expect(filas).to_have_text('No hay excepciones para este GTIN.')
                codigo_en_vista(pagina, embalaje, '7808771840565', 'gtin')

                panel.get_by_role('button', name='Agregar excepción', exact=True).click()
                expect(panel.get_by_label('GTIN de la excepción')).to_have_value(str(gtin.pk))
                expect(panel.locator('#bolsaResumen')).to_contain_text('Peso variable')
                panel.get_by_label('Tipo de embalaje').select_option(str(embalaje.pk))
                panel.get_by_label('Variedad Imprime').select_option(str(enlace.pk))
                panel.get_by_label('Código de bolsa').fill('0019260000781')
                panel.get_by_role('button', name='Guardar excepción').click()
                expect(panel.locator('#bolsaEstado')).to_have_text('Código de bolsa guardado.')
                expect(filas).to_contain_text('0019260000781')
                codigo_en_vista(pagina, embalaje, '0019260000781', 'variedad')
                codigo_en_vista(pagina, embalaje_habitual, '7808771840565', 'gtin')
                filtro.select_option('')
                expect(filas).to_contain_text('0001234567890')
                expect(filas).to_contain_text('0019260000781')
                filtro.select_option(str(gtin_fijo.pk))
                expect(filas).not_to_contain_text('0019260000781')

                filtro.select_option('')
                panel.get_by_role('button', name='Agregar excepción', exact=True).click()
                campo_gtin = panel.get_by_label('GTIN de la excepción')
                expect(campo_gtin).to_have_value('')
                expect(panel.get_by_role('button', name='Guardar excepción')).to_be_disabled()
                campo_gtin.select_option(str(gtin_fijo.pk))
                expect(panel.locator('#bolsaResumen')).to_contain_text('Peso fijo')
                expect(panel.get_by_label('Tipo de embalaje').locator('option')).to_have_text([
                    'Elige un embalaje', 'CL38WE',
                ])
                panel.get_by_role('button', name='Cancelar').click()
                filtro.select_option(str(gtin.pk))

                panel.get_by_role('button', name='Editar', exact=True).click()
                expect(panel.get_by_label('GTIN de la excepción')).to_be_disabled()
                panel.get_by_label('Código de bolsa').fill('0019260000782')
                panel.get_by_role('button', name='Guardar excepción').click()
                expect(filas).to_contain_text('0019260000782')
                codigo_en_vista(pagina, embalaje, '0019260000782', 'variedad')

                panel.get_by_role('button', name='Editar', exact=True).click()
                panel.get_by_role('checkbox', name='Usar este código').uncheck()
                panel.get_by_role('button', name='Guardar excepción').click()
                expect(filas).to_contain_text('Inactivo')
                codigo_en_vista(pagina, embalaje, '7808771840565', 'gtin')
                pagina.locator('#linkModal button[data-bs-dismiss="modal"]').last.click()
                pagina.locator('#portalHelpTrigger').click()
                expect(pagina.locator('#portalManualOverlay')).to_have_attribute('aria-hidden', 'false')
                expect(pagina.locator('#manual-tab-pti')).to_have_attribute('aria-selected', 'true')
                manual = pagina.locator('#manual-excepciones-bolsa')
                expect(manual).to_be_visible()
                expect(manual.get_by_role('heading', level=4)).to_have_text('Códigos de bolsa por embalaje')
                expect(manual.get_by_role('heading', level=5, name='Caso de uso con Sweet Favors™')).to_be_visible()
                expect(manual).to_contain_text('comparten el mismo GTIN')
                expect(manual).to_contain_text('Si ninguna excepción activa coincide')
                expect(manual).to_contain_text('0019260000781')
            finally:
                browser.close()

        self.assertTrue(ReglaCodigoBolsa.objects.filter(gtin=gtin, codigo='0019260000782', activo=False).exists())
        gtin.refresh_from_db()
        self.assertEqual((gtin.gtin, gtin.plu, gtin.cod_bolsa), ('17808771840562', '4056', '7808771840565'))

    def test_crea_ubicacion_y_pide_confirmacion_para_borrar_enlaces(self):
        gtin = GTIN.objects.create(gtin='17808771840562')
        embalaje = TipoEmbalaje.objects.create(dato='BZUNF')
        ReglaCodigoBolsa.objects.create(gtin=gtin, tipo_embalaje=embalaje, codigo='00123')
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome')
            try:
                contexto = browser.new_context()
                contexto.add_cookies([{
                    'name': 'sessionid', 'value': self.client.cookies['sessionid'].value, 'url': self.live_server_url,
                }])
                pagina = contexto.new_page()
                pagina.goto(self.live_server_url + '/vistas/pti/', wait_until='domcontentloaded')
                pagina.locator('#explorerModel').select_option('packing')
                pagina.locator('#btnQuickAdd').click()
                guardar = pagina.locator('#catalogSubmit')
                expect(guardar).to_be_enabled()
                expect(pagina.locator('#catalogField-localidad, #catalogField-direccion')).to_have_count(0)
                pagina.locator('#catalogField-dato').fill('Packing nuevo')
                pagina.locator('#catalogField-csp').fill('123456')
                pagina.locator('#catalogUbicacion').select_option('nueva')
                for campo, valor in (
                    ('region', 'Coquimbo'), ('provincia', 'Elqui'), ('comuna', 'Vicuña'),
                    ('ggn', '04123'), ('gln', '07654'),
                ):
                    pagina.locator(f'#catalogUbicacion-{campo}').fill(valor)
                with pagina.expect_response('**/catalog/create/') as alta:
                    guardar.click()
                self.assertEqual(alta.value.status, 200)
                expect(pagina.locator('#catalogModal')).to_be_hidden()

                pagina.locator('#explorerModel').select_option('tipo_embalaje')
                pagina.locator('[data-action="order"]').click()
                pagina.locator(f'#explorerTableBody [data-del-id="{embalaje.pk}"]').click()
                expect(guardar).to_be_enabled()
                alertas = []

                def cancelar(dialogo):
                    alertas.append(dialogo.message)
                    dialogo.dismiss()

                pagina.once('dialog', cancelar)
                guardar.click()
                expect(guardar).to_be_enabled()
                self.assertIn('1 código de bolsa por embalaje', alertas[0])
                expect(pagina.locator('#catalogModal')).to_be_visible()
                pagina.once('dialog', lambda dialogo: dialogo.accept())
                with pagina.expect_response(lambda r: r.url.endswith('/catalog/delete/') and r.request.method == 'POST') as borrado:
                    guardar.click()
                self.assertEqual(borrado.value.status, 200)
            finally:
                browser.close()

        self.assertEqual(Packing.objects.get(dato='Packing nuevo').ubicacion.ggn, '04123')
        self.assertFalse(ReglaCodigoBolsa.objects.filter(tipo_embalaje=embalaje).exists())
