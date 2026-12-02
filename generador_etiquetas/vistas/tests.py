import json
from datetime import datetime, timedelta, timezone as utc_timezone
from unittest.mock import patch
from uuid import uuid4
from django.db import transaction
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from etiquetasapp.actualizaciones import MENSAJE_ADMINISTRACION, revisiones_catalogo
from etiquetasapp.models import (
    CategoriaSAG, Color, GeneracionEtiqueta, InstalacionPTI, LecturaMensajeCatalogo, MensajeActualizacion, Peso,
    VersionCatalogoPTI, calibre_citrico,
)


class CategoriaSAGReorderTests(TestCase):
    """
    Suite de pruebas automatizadas para la funcionalidad de reordenamiento
    por arrastrar y soltar (drag & drop) y persistencia en base de datos.
    """

    def setUp(self):
        self.user = User.objects.create_user(username='admin_test', password='password123')
        self.client = Client()

        # Limpiar y poblar registros controlados de CategoriaSAG
        CategoriaSAG.objects.all().delete()
        self.cat1 = CategoriaSAG.objects.create(nombre='Normal', orden=1)
        self.cat2 = CategoriaSAG.objects.create(nombre='Europa', orden=2)
        self.cat3 = CategoriaSAG.objects.create(nombre='Especial', orden=3)

    def test_reorder_endpoint_authenticated_success(self):
        """1. Reorder endpoint with valid ordered_ids updates orden in DB and returns 200 OK."""
        self.client.login(username='admin_test', password='password123')
        new_order = [self.cat3.id, self.cat1.id, self.cat2.id]
        revision_inicial = VersionCatalogoPTI.objects.get(pk=1).revision

        response = self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": new_order}),
            content_type='application/json'
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data.get('ok'))
        self.assertTrue(data.get('success'))
        self.assertEqual(data.get('count'), 3)

        # Verificar persistencia en base de datos
        self.cat3.refresh_from_db()
        self.cat1.refresh_from_db()
        self.cat2.refresh_from_db()

        self.assertEqual(self.cat3.orden, 1)
        self.assertEqual(self.cat1.orden, 2)
        self.assertEqual(self.cat2.orden, 3)
        self.assertEqual(VersionCatalogoPTI.objects.get(pk=1).revision, revision_inicial + 1)
        mensajes = self.client.get(reverse('historial_catalogo')).json()['mensajes']
        self.assertEqual(sum(m['detalle'] == 'Se cambió el orden del catálogo de CAT (SAG).' for m in mensajes), 1)

        self.client.post(
            reverse('pti_catalog_reorder'),
            data={"model": "cat_sag", "ordered_ids": new_order},
            content_type='application/json',
        )
        self.assertEqual(VersionCatalogoPTI.objects.get(pk=1).revision, revision_inicial + 1)

    def test_reorder_reflection_in_pti_catalog_list(self):
        """2. Reorder reflection in pti_catalog_list endpoint."""
        self.client.login(username='admin_test', password='password123')
        new_order = [self.cat2.id, self.cat3.id, self.cat1.id]

        reorder_res = self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": new_order}),
            content_type='application/json'
        )
        self.assertEqual(reorder_res.status_code, 200)

        # Consultar la lista a través de pti_catalog_list
        list_res = self.client.get(reverse('pti_catalog_list') + '?model=cat_sag')
        self.assertEqual(list_res.status_code, 200)
        results = list_res.json().get('results', [])

        returned_ids = [item['id'] for item in results]
        self.assertEqual(returned_ids, new_order)

        # Verificar que 'orden' se incluye en cada elemento
        self.assertEqual(results[0]['orden'], 1)
        self.assertEqual(results[1]['orden'], 2)
        self.assertEqual(results[2]['orden'], 3)

    def test_reorder_reflection_in_model_objects_all_and_views(self):
        """3. Reorder reflection in CategoriaSAG.objects.all() and PTIView context."""
        self.client.login(username='admin_test', password='password123')
        new_order = [self.cat3.id, self.cat2.id, self.cat1.id]

        self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": new_order}),
            content_type='application/json'
        )

        # CategoriaSAG.objects.all() debe reflejar ordering = ['orden', 'nombre']
        db_ordered_ids = list(CategoriaSAG.objects.all().values_list('id', flat=True))
        self.assertEqual(db_ordered_ids, new_order)

        # Contexto de PTIView
        pti_res = self.client.get(reverse('pti'))
        self.assertEqual(pti_res.status_code, 200)
        context_ids = list(pti_res.context['cat_sags'].values_list('id', flat=True))
        self.assertEqual(context_ids, new_order)

    def test_validation_error_duplicate_ids(self):
        """4. Validation error on duplicate IDs returns 400 Bad Request."""
        self.client.login(username='admin_test', password='password123')
        duplicate_order = [self.cat1.id, self.cat1.id, self.cat2.id]

        response = self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": duplicate_order}),
            content_type='application/json'
        )

        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertFalse(data.get('ok'))
        self.assertEqual(data.get('error'), 'duplicate_ids')

    def test_validation_error_nonexistent_ids(self):
        """5. Validation error on non-existent IDs returns 404 Not Found."""
        self.client.login(username='admin_test', password='password123')
        invalid_order = [self.cat1.id, 999999]

        response = self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": invalid_order}),
            content_type='application/json'
        )

        self.assertEqual(response.status_code, 404)
        data = response.json()
        self.assertFalse(data.get('ok'))
        self.assertEqual(data.get('error'), 'not_found')

    def test_unauthenticated_requests_rejected(self):
        """6. Unauthenticated requests are rejected with redirect to login."""
        # Cliente sin autenticar
        response = self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": [self.cat1.id, self.cat2.id]}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn('/vistas/login/', response.headers.get('Location', ''))

    def test_csrf_enforcement(self):
        """7. CSRF protection enforcement on mutating reorder endpoint."""
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.login(username='admin_test', password='password123')

        # Intento sin token CSRF -> debe ser rechazado con 403 Forbidden
        response_without_csrf = csrf_client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": [self.cat2.id, self.cat1.id]}),
            content_type='application/json'
        )
        self.assertEqual(response_without_csrf.status_code, 403)

        # Con token CSRF obtenido de cookie de sesión -> 200 OK
        get_res = csrf_client.get(reverse('ventana'))
        csrf_token = csrf_client.cookies.get('csrftoken').value
        response_with_csrf = csrf_client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": [self.cat2.id, self.cat1.id]}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf_token
        )
        self.assertEqual(response_with_csrf.status_code, 200)

    def test_method_not_allowed(self):
        """8. Non-POST requests return 405 Method Not Allowed."""
        self.client.login(username='admin_test', password='password123')
        response = self.client.get(reverse('pti_catalog_reorder'))
        self.assertEqual(response.status_code, 405)

    def test_model_unsupported_validation(self):
        """Los catálogos de cítricos usan un explorador sin reordenamiento."""
        self.client.login(username='admin_test', password='password123')
        c1 = calibre_citrico.objects.create(dato='2A')
        c2 = calibre_citrico.objects.create(dato='3A')

        response = self.client.post(
            reverse('pti_catalog_reorder'),
            data={"model": "calibre_citrico", "ordered_ids": [c2.id, c1.id]},
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json().get('error'), 'unsupported')

    def test_reorder_peso_updates_catalog_and_pti_options_only_for_peso(self):
        self.client.force_login(self.user)
        primero = Peso.objects.create(dato='11 lb', activo=True)
        segundo = Peso.objects.create(dato='22 lb', activo=True)
        orden = [segundo.id, primero.id]

        response = self.client.post(
            reverse('pti_catalog_reorder'),
            data={'model': 'peso', 'ordered_ids': orden},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 2)

        nuevo = Peso.objects.create(dato='00 lb', activo=True)
        listado = self.client.get(reverse('pti_catalog_list'), {'model': 'peso'}).json()['results']
        self.assertEqual([fila['id'] for fila in listado], orden + [nuevo.id])
        self.assertEqual([fila['orden'] for fila in listado], [1, 2, 3])
        self.assertEqual(list(CategoriaSAG.objects.values_list('orden', flat=True)), [1, 2, 3])

        vista_previa = self.client.get(reverse('pti_preview_options'), {'peso': primero.id}).json()
        self.assertEqual([fila['id'] for fila in vista_previa['opciones']['peso']], orden + [nuevo.id])
        self.assertEqual(vista_previa['seleccion']['peso'], primero.id)

    def test_invalid_payload_format(self):
        """10. Malformed payload formats return 400 Bad Request."""
        self.client.login(username='admin_test', password='password123')

        # ordered_ids no es lista
        res1 = self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": "invalid"}),
            content_type='application/json'
        )
        self.assertEqual(res1.status_code, 400)
        self.assertEqual(res1.json().get('error'), 'invalid_payload')

        # ordered_ids contiene elementos no enteros
        res2 = self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "ordered_ids": ["abc", "def"]}),
            content_type='application/json'
        )
        self.assertEqual(res2.status_code, 400)
        self.assertEqual(res2.json().get('error'), 'invalid_ids')

    def test_pti_catalog_create_assigns_max_order_plus_one(self):
        """11. Creating new item in model with orden appends at the end (max_orden + 1)."""
        self.client.login(username='admin_test', password='password123')

        res = self.client.post(
            reverse('pti_catalog_create'),
            data=json.dumps({"model": "cat_sag", "nombre": "Exportación Premium"}),
            content_type='application/json'
        )
        self.assertEqual(res.status_code, 200)
        new_id = res.json().get('id')
        new_obj = CategoriaSAG.objects.get(pk=new_id)

        # Teníamos 3 objetos con orden 1, 2, 3 -> el nuevo debe tener orden 4
        self.assertEqual(new_obj.orden, 4)

    def test_alternative_payload_formats(self):
        """12. Reorder endpoint tolerates 'order_ids' and 'items' payload structures."""
        self.client.login(username='admin_test', password='password123')

        # Formato 'order_ids'
        res1 = self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({"model": "cat_sag", "order_ids": [self.cat2.id, self.cat1.id, self.cat3.id]}),
            content_type='application/json'
        )
        self.assertEqual(res1.status_code, 200)
        self.cat2.refresh_from_db()
        self.assertEqual(self.cat2.orden, 1)

        # Formato 'items'
        res2 = self.client.post(
            reverse('pti_catalog_reorder'),
            data=json.dumps({
                "model": "cat_sag",
                "items": [{"id": self.cat1.id}, {"id": self.cat3.id}, {"id": self.cat2.id}]
            }),
            content_type='application/json'
        )
        self.assertEqual(res2.status_code, 200)
        self.cat1.refresh_from_db()
        self.assertEqual(self.cat1.orden, 1)


class ActualizacionesPTITests(TestCase):
    def test_bandeja_cuenta_todas_las_paginas_y_registra_cada_lectura(self):
        historial = reverse('historial_catalogo')
        marcar = reverse('marcar_mensaje_leido')
        equipo = InstalacionPTI.objects.create(id=uuid4(), equipo='PC-LECTOR')
        otro = InstalacionPTI.objects.create(id=uuid4(), equipo='PC-OTRO')
        avisos = MensajeActualizacion.objects.bulk_create([
            MensajeActualizacion(modulo=MENSAJE_ADMINISTRACION, asunto=f'Aviso {i}', detalle=f'Mensaje {i}')
            for i in range(25)
        ])
        ahora = datetime.now(utc_timezone.utc)
        for indice, aviso in enumerate(avisos):
            aviso.fecha = ahora - timedelta(seconds=30 - indice)
        MensajeActualizacion.objects.bulk_update(avisos, ['fecha'])
        MensajeActualizacion.objects.filter(pk=avisos[0].pk).update(retirado_en=datetime.now(utc_timezone.utc))
        consulta = {'instalacion': str(equipo.pk)}
        primera = self.client.get(historial, consulta).json()
        self.assertEqual((len(primera['mensajes']), primera['sin_leer']), (20, 24))
        self.assertTrue(primera['siguiente'])
        segunda = self.client.get(historial, dict(consulta, pagina=2)).json()
        self.assertEqual((len(segunda['mensajes']), segunda['sin_leer']), (4, 24))
        objetivo = segunda['mensajes'][0]
        self.assertFalse(objetivo['leido'])
        self.assertTrue(objetivo['asunto'].startswith('Aviso'))

        for _ in range(2):
            respuesta = self.client.post(marcar, dict(consulta, mensaje=objetivo['id']), content_type='application/json')
            self.assertEqual(respuesta.json()['sin_leer'], 23)
        self.assertEqual(LecturaMensajeCatalogo.objects.count(), 1)
        segunda = self.client.get(historial, dict(consulta, pagina=2)).json()
        self.assertTrue(segunda['mensajes'][0]['leido'])
        self.assertEqual(self.client.get(historial, {'instalacion': str(otro.pk)}).json()['sin_leer'], 24)
        self.assertEqual(self.client.post(marcar, dict(consulta, mensaje=avisos[0].pk),
                                          content_type='application/json').status_code, 404)

        informe = {
            **consulta, 'equipo': equipo.equipo, 'en_uso': True,
            'revisiones_aplicadas': revisiones_catalogo(VersionCatalogoPTI.objects.get(pk=1)),
            'mensajes_vistos_hasta': avisos[1].fecha.isoformat(),
        }
        self.assertEqual(self.client.post(reverse('estado_instalacion_pti'), informe,
                                          content_type='application/json').status_code, 200)
        self.assertEqual(self.client.get(historial, consulta).json()['sin_leer'], 22)

    def test_marcar_todos_leidos_cubre_toda_la_bandeja_por_instalacion(self):
        historial = reverse('historial_catalogo')
        marcar = reverse('marcar_mensaje_leido')
        ahora = datetime(2026, 11, 26, 12, tzinfo=utc_timezone.utc)
        equipo = InstalacionPTI.objects.create(
            id=uuid4(), equipo='PC-LECTOR', mensajes_vistos_hasta=ahora - timedelta(days=2),
        )
        otro = InstalacionPTI.objects.create(id=uuid4(), equipo='PC-OTRO')
        avisos = MensajeActualizacion.objects.bulk_create([
            MensajeActualizacion(modulo=MENSAJE_ADMINISTRACION, asunto=f'Aviso {i}') for i in range(65)
        ])
        MensajeActualizacion.objects.filter(pk__in=[aviso.pk for aviso in avisos]).update(
            fecha=ahora - timedelta(days=1),
        )
        consulta = {'instalacion': str(equipo.pk)}
        self.assertEqual(self.client.get(historial, consulta).json()['sin_leer'], 65)

        with patch('etiquetasapp.actualizaciones.timezone.now', return_value=ahora):
            respuesta = self.client.post(marcar, dict(consulta, todos=True), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['sin_leer'], 0)
        ultima = self.client.get(historial, dict(consulta, pagina=4)).json()
        self.assertEqual(len(ultima['mensajes']), 5)
        self.assertTrue(all(mensaje['leido'] for mensaje in ultima['mensajes']))
        self.assertEqual(self.client.get(historial, {'instalacion': str(otro.pk)}).json()['sin_leer'], 65)

        nuevo = MensajeActualizacion.objects.create(modulo=MENSAJE_ADMINISTRACION, asunto='Aviso nuevo')
        MensajeActualizacion.objects.filter(pk=nuevo.pk).update(fecha=ahora + timedelta(seconds=1))
        with patch('etiquetasapp.actualizaciones.timezone.now', return_value=ahora):
            repetido = self.client.post(marcar, dict(consulta, todos=True), content_type='application/json')
        self.assertEqual(repetido.json()['sin_leer'], 1)
        reciente = self.client.get(historial, consulta).json()['mensajes'][0]
        self.assertEqual(reciente['id'], nuevo.pk)
        self.assertFalse(reciente['leido'])

    def test_retirar_mensaje_lo_oculta_en_el_generador_y_conserva_el_historial(self):
        publicado = MensajeActualizacion.objects.create(
            modulo=MENSAJE_ADMINISTRACION, asunto='Aviso publicado', detalle='Mensaje para retirar.',
        )
        otro = MensajeActualizacion.objects.create(
            modulo=MENSAJE_ADMINISTRACION, asunto='Otro aviso', detalle='Mensaje vigente.',
        )
        catalogo = MensajeActualizacion.objects.create(modulo='pti', revision=1, detalle='Cambio del catálogo.')
        ruta = reverse('retirar_mensaje_administracion', args=[publicado.pk])
        historial = reverse('historial_catalogo')
        self.assertContains(Client().get(historial), 'Mensaje para retirar.')

        self.client.force_login(User.objects.create_user(username='operador_retirar'))
        self.assertEqual(self.client.post(ruta).status_code, 302)
        self.assertContains(Client().get(historial), 'Mensaje para retirar.')

        admin = Client(enforce_csrf_checks=True)
        admin.force_login(User.objects.create_user(username='admin_retirar', is_staff=True))
        self.assertEqual(admin.get(ruta).status_code, 405)
        self.assertEqual(admin.post(ruta).status_code, 403)
        admin.get(reverse('mensajes_administracion'))
        csrf = {'csrfmiddlewaretoken': admin.cookies['csrftoken'].value}
        self.assertEqual(admin.post(reverse('retirar_mensaje_administracion', args=[catalogo.pk]), csrf).status_code, 404)
        self.assertContains(admin.post(ruta, csrf, follow=True), 'Mensaje retirado del generador.')
        publicado.refresh_from_db()
        retiro = publicado.retirado_en
        self.assertIsNotNone(retiro)
        self.assertContains(admin.post(ruta, csrf, follow=True), 'Este mensaje ya estaba retirado.')
        publicado.refresh_from_db()
        self.assertEqual(publicado.retirado_en, retiro)

        bandeja = Client().get(historial)
        self.assertNotContains(bandeja, publicado.detalle)
        self.assertContains(bandeja, otro.detalle)
        self.assertContains(bandeja, catalogo.detalle)
        panel = admin.get(reverse('mensajes_administracion'))
        self.assertNotIn(publicado, panel.context['publicados'])
        self.assertIn(publicado, panel.context['retirados'])
        self.assertContains(panel, publicado.asunto)
        self.assertContains(panel, 'Retirado el')

        # Eliminar definitivamente
        del_ruta = reverse('eliminar_mensaje_administracion', args=[publicado.pk])
        del_res = admin.post(del_ruta, csrf, follow=True)
        self.assertContains(del_res, 'Mensaje eliminado definitivamente.')
        self.assertFalse(MensajeActualizacion.objects.filter(pk=publicado.pk).exists())

    def test_mensaje_del_administrador_llega_al_generador_sin_repetirse(self):
        publicar = reverse('mensajes_administracion')
        historial = reverse('historial_catalogo')
        revision = VersionCatalogoPTI.objects.get(pk=1).revision
        datos = {
            'publicacion': str(uuid4()),
            'asunto': 'Cambio en el turno',
            'mensaje': 'Revisa el lote.\nEjemplo <etiqueta>.',
        }
        self.client.force_login(User.objects.create_user(username='operador_mensajes'))
        self.assertEqual(self.client.get(publicar).status_code, 302)
        self.assertEqual(self.client.post(publicar, datos).status_code, 302)
        self.assertFalse(MensajeActualizacion.objects.filter(modulo=MENSAJE_ADMINISTRACION).exists())

        autor = User.objects.create_user(username='admin_mensajes', is_staff=True)
        admin = Client(enforce_csrf_checks=True)
        admin.force_login(autor)
        self.assertContains(admin.get(reverse('actualizaciones_pti')), publicar)
        self.assertContains(admin.get(publicar), 'Publicar mensaje')
        self.assertEqual(admin.post(publicar, datos).status_code, 403)
        datos['csrfmiddlewaretoken'] = admin.cookies['csrftoken'].value
        self.assertContains(admin.post(publicar, dict(datos, mensaje='   ')), 'Escribe un mensaje.')
        self.assertFalse(MensajeActualizacion.objects.filter(modulo=MENSAJE_ADMINISTRACION).exists())

        self.assertContains(admin.post(publicar, datos, follow=True), 'Mensaje publicado.')
        self.assertContains(admin.post(publicar, datos, follow=True), 'Este mensaje ya se publicó.')
        aviso = MensajeActualizacion.objects.get(modulo=MENSAJE_ADMINISTRACION)
        self.assertEqual(aviso.autor, autor)
        self.assertContains(admin.get(publicar), 'Ejemplo &lt;etiqueta&gt;.')
        entrada = Client().get(historial).json()['mensajes'][0]
        self.assertEqual(entrada['modulo'], 'Administración')
        self.assertEqual(entrada['detalle'], 'Cambio en el turno\r\nRevisa el lote.\r\nEjemplo <etiqueta>.')
        self.assertEqual(VersionCatalogoPTI.objects.get(pk=1).revision, revision)

    @patch('django.utils.timezone.now', return_value=datetime(2026, 11, 20, 14, 0, tzinfo=utc_timezone.utc))
    def test_actividad_y_conteo_por_equipo_acepta_reintentos(self, reloj):
        panel = reverse('actualizaciones_pti')
        endpoint = reverse('estado_instalacion_pti')
        ahora = reloj.return_value
        ingreso = ahora - timedelta(minutes=30)
        ayer = ahora - timedelta(days=1)
        modulos = revisiones_catalogo(VersionCatalogoPTI.objects.get(pk=1))
        eventos = [
            {'id': str(uuid4()), 'modulo': 'pti', 'fecha': (ahora - timedelta(minutes=5)).isoformat()},
            {'id': str(uuid4()), 'modulo': 'ventana_uva', 'fecha': (ahora - timedelta(minutes=2)).isoformat()},
            {'id': str(uuid4()), 'modulo': 'ventana_citrico', 'fecha': ayer.isoformat()},
        ]
        reporte = {
            'instalacion': str(uuid4()), 'equipo': 'PC-ETIQUETAS',
            'revisiones_aplicadas': modulos, 'en_uso': True,
            'inicio_programa': ingreso.isoformat(), 'generaciones': eventos,
        }

        for _ in range(2):
            respuesta = self.client.post(endpoint, reporte, content_type='application/json')
            self.assertEqual(respuesta.status_code, 200)
            self.assertCountEqual(respuesta.json()['generaciones_recibidas'], [evento['id'] for evento in eventos])
        self.assertEqual(GeneracionEtiqueta.objects.count(), 3)

        self.client.force_login(User.objects.create_user(username='admin_actividad', is_staff=True))
        respuesta = self.client.get(panel, {'fragmento': '1'})
        equipo = respuesta.context['equipos'][0]
        self.assertEqual(equipo.primer_registro, ahora)
        self.assertEqual(equipo.ultimo_ingreso, ingreso)
        self.assertEqual(equipo.ultimo_contacto, ahora)
        self.assertEqual(equipo.conteo_desde, ayer)
        self.assertEqual(equipo.ultima_etiqueta, ahora - timedelta(minutes=2))
        self.assertEqual(equipo.inactivo_desde, equipo.ultima_etiqueta)
        self.assertEqual((equipo.etiquetas_hoy, equipo.etiquetas_total), (2, 3))
        self.assertEqual([m['etiquetas_hoy'] for m in equipo.estado_modulos], [1, 1, 0])
        self.assertEqual([m['etiquetas_total'] for m in equipo.estado_modulos], [1, 1, 1])
        self.assertContains(respuesta, 'Sin generar por 2')

        nuevo_ingreso = ahora - timedelta(minutes=1)
        nuevo = dict(reporte, inicio_programa=nuevo_ingreso.isoformat(), generaciones=[])
        self.client.post(endpoint, nuevo, content_type='application/json')
        self.client.post(endpoint, dict(reporte, en_uso=False), content_type='application/json')
        equipo = self.client.get(panel).context['equipos'][0]
        self.assertTrue(equipo.en_uso)
        self.assertEqual(equipo.ultimo_ingreso, nuevo_ingreso)
        self.assertEqual(equipo.inactivo_desde, nuevo_ingreso)

        self.client.post(endpoint, dict(nuevo, en_uso=False), content_type='application/json')
        reloj.return_value = ahora + timedelta(minutes=4)
        respuesta = self.client.get(panel)
        equipo = respuesta.context['equipos'][0]
        self.assertFalse(equipo.en_uso)
        self.assertEqual(equipo.inactivo_desde, equipo.ultimo_contacto)
        self.assertContains(respuesta, 'Hace 4')

    def test_historial_del_catalogo_incluye_el_gtin_y_conserva_su_valor(self):
        self.client.force_login(User.objects.create_user(username='operador_catalogo'))
        datos = {'model': 'gtin', 'gtin': '01780877183491', 'peso_fijo': True}
        alta = self.client.post(reverse('pti_catalog_create'), datos, content_type='application/json')
        self.assertTrue(alta.json()['created'])
        repetida = self.client.post(reverse('pti_catalog_create'), datos, content_type='application/json')
        self.assertFalse(repetida.json()['created'])

        datos.update(id=alta.json()['id'], gtin='01780877183492')
        self.assertEqual(self.client.post(reverse('pti_catalog_update'), datos, content_type='application/json').status_code, 200)
        borrado = reverse('pti_catalog_delete')
        impacto = self.client.get(borrado, datos).json()
        self.assertEqual(self.client.post(borrado, {**datos, 'confirmacion': impacto['confirmacion']},
                                         content_type='application/json').status_code, 200)

        historial = Client().get(reverse('historial_catalogo')).json()['mensajes']
        self.assertEqual([mensaje['detalle'] for mensaje in historial], [
            'Se eliminó el GTIN 01780877183492.',
            'Se modificó el GTIN 01780877183492.',
            'Se agregó un nuevo GTIN 01780877183491.',
        ])

    def test_panel_abre_y_se_actualiza_sin_revision_registrada(self):
        VersionCatalogoPTI.objects.filter(pk=1).delete()
        admin = User.objects.create_user(username='admin_panel_inicial', is_staff=True)
        self.client.force_login(admin)
        panel = reverse('actualizaciones_pti')
        revisiones = {'pti': 1, 'ventana_uva': 1, 'ventana_citrico': 1}

        for parametros in ({}, {'fragmento': '1'}):
            with self.subTest(parametros=parametros):
                respuesta = self.client.get(panel, parametros)
                self.assertContains(respuesta, 'id="estado-actualizaciones"')
                self.assertEqual(
                    {modulo['clave']: modulo['revision'] for modulo in respuesta.context['modulos']},
                    revisiones,
                )
        self.assertFalse(VersionCatalogoPTI.objects.filter(pk=1).exists())

    def test_primer_contacto_registra_la_revision_inicial_si_falta(self):
        VersionCatalogoPTI.objects.filter(pk=1).delete()
        endpoint = reverse('estado_instalacion_pti')
        instalacion = uuid4()
        revisiones = {'pti': 1, 'ventana_uva': 1, 'ventana_citrico': 1}
        reporte = {
            'instalacion': str(instalacion), 'equipo': 'PC-INICIAL',
            'revisiones_aplicadas': revisiones, 'en_uso': True,
        }

        for _ in range(2):
            respuesta = self.client.post(endpoint, reporte, content_type='application/json')
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta.json()['revision'], 1)
            self.assertEqual(respuesta.json()['revisiones'], revisiones)
        self.assertEqual(VersionCatalogoPTI.objects.get(pk=1).revision, 1)
        self.assertEqual(InstalacionPTI.objects.get(pk=instalacion).revisiones_aplicadas, revisiones)

    def test_panel_solo_para_staff_y_seguimiento_por_instalacion(self):
        panel = reverse('actualizaciones_pti')
        endpoint = reverse('estado_instalacion_pti')
        revision = VersionCatalogoPTI.objects.get(pk=1).revision
        juan = User.objects.create_user(username='operador')
        self.client.force_login(juan)
        self.assertEqual(self.client.get(panel).status_code, 302)
        self.assertNotContains(self.client.get(reverse('menu_principal')), panel)

        instalacion = str(uuid4())
        reporte = {'instalacion': instalacion, 'equipo': 'PC-A', 'revision_aplicada': revision}
        for _ in range(2):
            respuesta = self.client.post(endpoint, reporte, content_type='application/json')
            self.assertIsNone(respuesta.json()['revision'])
            self.assertEqual(respuesta.json()['revisiones']['pti'], revision)
        equipo_pendiente = {'instalacion': str(uuid4()), 'equipo': 'PC-B', 'revision_aplicada': None}
        self.assertEqual(self.client.post(endpoint, equipo_pendiente, content_type='application/json').status_code, 200)
        self.assertEqual(InstalacionPTI.objects.count(), 2)

        admin = User.objects.create_user(username='administrador', is_staff=True)
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse('menu_principal')), panel)
        respuesta_panel = self.client.get(panel)
        self.assertContains(respuesta_panel, 'Nombre del equipo')
        self.assertContains(respuesta_panel, 'PC-A')
        self.assertContains(respuesta_panel, 'PC-B')
        modulos = {modulo['clave']: modulo for modulo in respuesta_panel.context['modulos']}
        self.assertEqual((modulos['pti']['actualizados'], modulos['pti']['pendientes']), (1, 1))

        Color.objects.create(nombre='Color de prueba')
        modulos = {modulo['clave']: modulo for modulo in self.client.get(panel).context['modulos']}
        self.assertEqual((modulos['pti']['actualizados'], modulos['pti']['pendientes']), (0, 2))
        self.assertEqual(modulos['ventana_uva']['actualizados'], 1)

    def test_estado_instalacion_unifica_duplicados_por_nombre_de_equipo(self):
        endpoint = reverse('estado_instalacion_pti')
        revision = VersionCatalogoPTI.objects.get(pk=1).revision
        id_viejo = uuid4()
        id_nuevo = uuid4()
        etiqueta_id = str(uuid4())
        self.client.post(endpoint, {
            'instalacion': str(id_viejo), 'equipo': 'DESKTOP-TEST',
            'revisiones_aplicadas': {'pti': revision, 'ventana_uva': revision, 'ventana_citrico': revision},
            'en_uso': True,
            'generaciones': [{'id': etiqueta_id, 'modulo': 'pti', 'fecha': '2026-11-26T12:00:00Z'}],
        }, content_type='application/json')
        respuesta = self.client.post(endpoint, {
            'instalacion': str(id_nuevo), 'equipo': 'DESKTOP-TEST',
            'revisiones_aplicadas': {'pti': revision, 'ventana_uva': revision, 'ventana_citrico': revision},
            'en_uso': True,
        }, content_type='application/json')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(InstalacionPTI.objects.filter(equipo='DESKTOP-TEST').count(), 1)
        self.assertTrue(InstalacionPTI.objects.filter(pk=id_nuevo).exists())
        self.assertEqual(GeneracionEtiqueta.objects.filter(instalacion_id=id_nuevo).count(), 1)

    @patch('django.utils.timezone.now', return_value=datetime(2026, 11, 26, 14, tzinfo=utc_timezone.utc))
    def test_panel_agrupa_instalaciones_por_nombre_y_conserva_su_actividad(self, reloj):
        panel = reverse('actualizaciones_pti')
        ahora = reloj.return_value
        ayer = ahora - timedelta(days=1)
        primer_registro = ahora - timedelta(days=3)
        ultimo_ingreso = ahora - timedelta(minutes=5)
        ultima_etiqueta = ahora - timedelta(minutes=2)
        revisiones = revisiones_catalogo(VersionCatalogoPTI.objects.get(pk=1))

        anterior = InstalacionPTI.objects.create(
            id=uuid4(), equipo=' pc-rotulos ', revisiones_aplicadas=dict(revisiones, pti=None),
            primer_registro=primer_registro, conteo_desde=primer_registro,
            ultimo_ingreso=ayer, en_uso_hasta=ayer,
        )
        InstalacionPTI.objects.filter(pk=anterior.pk).update(ultimo_contacto=ayer)
        nueva = InstalacionPTI.objects.create(
            id=uuid4(), equipo='PC-ROTULOS', revisiones_aplicadas=revisiones,
            primer_registro=ahora, conteo_desde=ahora, ultimo_ingreso=ultimo_ingreso,
            en_uso_hasta=ahora + timedelta(minutes=1),
        )
        distinto = InstalacionPTI.objects.create(id=uuid4(), equipo='PC-OTRO', revisiones_aplicadas=revisiones)
        GeneracionEtiqueta.objects.bulk_create([
            GeneracionEtiqueta(id=uuid4(), instalacion=anterior, modulo='pti', fecha=ayer),
            GeneracionEtiqueta(id=uuid4(), instalacion=anterior, modulo='ventana_uva', fecha=ultimo_ingreso),
            GeneracionEtiqueta(id=uuid4(), instalacion=nueva, modulo='pti', fecha=ultima_etiqueta),
            GeneracionEtiqueta(id=uuid4(), instalacion=distinto, modulo='ventana_citrico', fecha=ahora),
        ])

        self.client.force_login(User.objects.create_user(username='supervisor_equipos', is_staff=True))
        respuesta = self.client.get(panel, {'fragmento': '1'})
        self.assertContains(respuesta, '2 en total · 1 en uso')
        self.assertContains(respuesta, 'PC-ROTULOS', count=1)
        estados = {equipo.equipo: equipo for equipo in respuesta.context['equipos']}
        self.assertEqual(set(estados), {'PC-ROTULOS', 'PC-OTRO'})
        equipo = estados['PC-ROTULOS']
        self.assertEqual(equipo.primer_registro, primer_registro)
        self.assertEqual(equipo.conteo_desde, primer_registro)
        self.assertEqual(equipo.ultimo_contacto, ahora)
        self.assertEqual(equipo.ultimo_ingreso, ultimo_ingreso)
        self.assertEqual(equipo.ultima_etiqueta, ultima_etiqueta)
        self.assertEqual((equipo.etiquetas_hoy, equipo.etiquetas_total), (2, 3))
        self.assertEqual([estado['etiquetas_total'] for estado in equipo.estado_modulos], [2, 1, 0])
        self.assertTrue(equipo.estado_modulos[0]['actualizado'])
        self.assertEqual([m['actualizados'] for m in respuesta.context['modulos']], [2, 2, 2])
        self.assertEqual([m['etiquetas_hoy'] for m in respuesta.context['modulos']], [1, 1, 1])

        InstalacionPTI.objects.filter(pk=anterior.pk).update(en_uso_hasta=ahora + timedelta(minutes=1))
        respuesta = self.client.get(panel)
        self.assertEqual(respuesta.context['en_uso'], 1)
        pti = respuesta.context['modulos'][0]
        self.assertEqual((pti['actualizados'], pti['pendientes'], pti['pendientes_en_uso']), (1, 1, 1))
        self.assertEqual(InstalacionPTI.objects.count(), 3)
        self.assertEqual(GeneracionEtiqueta.objects.count(), 4)

    def test_aviso_solo_para_modulo_pendiente_en_uso_y_mensaje_al_aplicar(self):
        panel = reverse('actualizaciones_pti')
        endpoint = reverse('estado_instalacion_pti')
        self.client.force_login(User.objects.create_user(username='supervisor', is_staff=True))
        revisiones = revisiones_catalogo(VersionCatalogoPTI.objects.get(pk=1))
        reporte = {'instalacion': str(uuid4()), 'equipo': 'PC-VENTANA',
            'revisiones_aplicadas': revisiones, 'en_uso': True}
        self.assertEqual(self.client.post(endpoint, reporte, content_type='application/json').status_code, 200)

        calibre_citrico.objects.create(dato='Calibre de prueba')
        actual = dict(revisiones, ventana_citrico=revisiones['ventana_citrico'] + 1)
        self.assertEqual(revisiones_catalogo(VersionCatalogoPTI.objects.get(pk=1)), actual)
        modulos = {modulo['clave']: modulo for modulo in self.client.get(panel).context['modulos']}
        self.assertEqual([modulo['pendientes_en_uso'] for modulo in modulos.values()], [0, 0, 1])

        reporte['en_uso'] = False
        self.client.post(endpoint, reporte, content_type='application/json')
        estado = self.client.get(panel, {'fragmento': '1'})
        self.assertEqual(estado.context['en_uso'], 0)
        self.assertTrue(all(modulo['pendientes_en_uso'] == 0 for modulo in estado.context['modulos']))

        reporte['revisiones_aplicadas'] = actual
        for _ in range(2):
            self.client.post(endpoint, reporte, content_type='application/json')
        self.assertEqual(MensajeActualizacion.objects.filter(
            instalacion_id=reporte['instalacion'], modulo='ventana_citrico', revision=actual['ventana_citrico']).count(), 1)
        self.assertContains(self.client.get(panel), 'PC-VENTANA actualizó Ventana Cítrico')
        self.assertNotContains(Client().get(reverse('historial_catalogo')), 'PC-VENTANA')

    def test_cancelar_cambio_no_publica_revision(self):
        revision = VersionCatalogoPTI.objects.get(pk=1).revision
        with transaction.atomic():
            Color.objects.create(nombre='No guardar')
            transaction.set_rollback(True)
        self.assertEqual(VersionCatalogoPTI.objects.get(pk=1).revision, revision)

        color = Color.objects.create(nombre='Temporal')
        self.assertEqual(VersionCatalogoPTI.objects.get(pk=1).revision, revision + 1)
        color.delete()
        self.assertEqual(VersionCatalogoPTI.objects.get(pk=1).revision, revision + 2)


class ManualInteractivoPortalTests(TestCase):
    """
    Comprueba el acceso al manual, la cobertura de las pantallas y la práctica
    con los datos de una etiqueta PTI.
    """

    def setUp(self):
        self.staff_user = User.objects.create_user(
            username='operador_admin',
            password='testpassword123',
            is_staff=True,
            is_active=True
        )
        self.client = Client()
        self.client.login(username='operador_admin', password='testpassword123')

    def test_manual_trigger_and_dialog_in_all_portal_views(self):
        """Verifica que el icono de pregunta y la ventana modal estén en todas las páginas del portal."""
        urls_a_probar = [
            reverse('menu_principal'),
            reverse('pti'),
            reverse('ventana'),
            reverse('ventana_uva'),
            reverse('ventana_citrico'),
            reverse('actualizaciones_pti'),
            reverse('mensajes_administracion'),
            reverse('temporadas_administracion'),
        ]

        for url in urls_a_probar:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                # Botón de ayuda con icono de signo de pregunta
                self.assertContains(response, 'id="portalHelpTrigger"')
                self.assertContains(response, 'bi-question-circle')
                # Estructura del modal interactivo
                self.assertContains(response, 'id="portalManualOverlay"')
                self.assertContains(response, 'id="manualSearchInput"')
                self.assertContains(response, 'id="portalManualCloseBtn"')

    def test_manual_covers_all_screens_and_buttons(self):
        """Verifica que el manual describa las pantallas principales y sus botones operativos."""
        response = self.client.get(reverse('pti'))
        self.assertEqual(response.status_code, 200)

        # Secciones por pantalla
        self.assertContains(response, 'data-section="relaciones"')
        self.assertContains(response, 'data-section="pti"')
        self.assertContains(response, 'data-section="ventana_uva"')
        self.assertContains(response, 'data-section="ventana_citrico"')
        self.assertContains(response, 'data-section="actualizaciones"')
        self.assertContains(response, 'data-section="mensajes"')
        self.assertContains(response, 'data-section="temporadas"')
        self.assertContains(response, 'data-section="vista-previa"')

        # Botones y acciones operativas documentadas
        self.assertContains(response, 'Agregar')
        self.assertContains(response, 'Editar')
        self.assertContains(response, 'Enlazar')
        self.assertContains(response, 'Configurar orden')
        self.assertContains(response, 'Activar o desactivar')
        self.assertContains(response, 'Eliminar')
        self.assertContains(response, 'Actualizar vista')
        self.assertContains(response, 'Publicar mensaje')
        self.assertContains(response, 'Retirar del generador')
        self.assertContains(response, 'Guardar')
        self.assertContains(response, 'Temporada Activa')
        self.assertContains(response, 'Manual del portal')
        self.assertContains(response, 'Vista previa de PTI')
        self.assertContains(response, 'Generar vista previa')
        self.assertContains(response, 'Descargar PNG')

    def test_manual_covers_critical_table_relations_and_deactivation_impact(self):
        """Verifica la cobertura del impacto operativo al desactivar o eliminar elementos asociados en lenguaje natural y la presencia del simulador."""
        response = self.client.get(reverse('menu_principal'))
        self.assertEqual(response.status_code, 200)

        # El manual distingue el GTIN manual y los datos impresos en la bolsa.
        self.assertContains(response, 'Qué datos van juntos')
        self.assertContains(response, 'comprueba que esté activo')
        self.assertContains(response, 'Variedad con Variedad Imprime')
        self.assertContains(response, 'Variedad Imprime con GTIN')
        self.assertContains(response, 'Datos de origen (trazabilidad)')
        self.assertContains(response, 'escribe el número completo que te indicaron para la etiqueta')
        self.assertContains(response, 'PLU (4 dígitos)')
        self.assertContains(response, 'Copia los ceros iniciales')
        self.assertContains(response, 'la etiqueta se genera sin la barra inferior')
        self.assertContains(response, 'Corregir un código de bolsa')
        self.assertContains(response, 'Cambiar el orden de una lista')

        # La guía explica los datos digitados y los que se calculan, con números de ejemplo.
        self.assertContains(response, 'data-section="campos-pti"')
        self.assertContains(response, '(01) GTIN')
        self.assertContains(response, '(13) Fecha de embalaje')
        self.assertContains(response, '(10) Código de lote')
        self.assertContains(response, '90367110406')
        self.assertContains(response, '841139100007')
        self.assertContains(response, 'Pack Date (Fecha Walmart)')
        self.assertContains(response, '4869')

        # La práctica usa las mismas opciones y el mismo renderizador que la vista previa.
        self.assertContains(response, 'Practica con una etiqueta PTI')
        self.assertContains(response, f'data-opciones="{reverse("pti_preview_options")}"')
        self.assertContains(response, f'data-vista="{reverse("pti_preview_png")}"')
        self.assertContains(response, 'id="simProductorSelect"')
        self.assertContains(response, 'id="simVariedadSelect"')
        self.assertContains(response, 'id="simPesoFijo"')
        self.assertContains(response, 'id="simFecha"')
        self.assertContains(response, 'id="btnSimRomperEnlace"')
        self.assertContains(response, 'id="btnSimRestaurar"')
        self.assertContains(response, 'id="manual-conexion-trazabilidad"')
        self.assertContains(response, 'id="manual-agregar-trazabilidad"')
        self.assertContains(response, 'id="manual-modificar-enlace"')
        self.assertContains(response, 'id="manual-quitar-gtin"')
        self.assertContains(response, 'id="manual-eliminar-dato"')
        self.assertContains(response, 'id="manual-actualizar-generador"')
        self.assertContains(response, 'Generador de Etiquetas sigue igual')
        self.assertContains(response, 'Una fecha fuera de rango')
        self.assertContains(response, 'Casos de uso de PTI')
        self.assertContains(response, 'Biblia de Atacama')
        self.assertContains(response, 'Elegir entre dos SdP del mismo lote')

    def test_manual_explains_data_movements_and_system_effects(self):
        """Verifica la explicación de movimientos de datos en lenguaje cotidiano y amigable."""
        response = self.client.get(reverse('actualizaciones_pti'))
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, 'Vuelve a cargar el estado de los equipos')
        self.assertContains(response, 'el portal aún no tiene confirmación de esa actualización')
        self.assertContains(response, 'para seguir con tu copia actual')
        self.assertContains(response, 'Actualizar catálogo')
        self.assertContains(response, 'confirma el asunto y la fecha en')
        self.assertContains(response, 'Solo una queda activa')
        self.assertContains(response, 'Si el código es inválido, verás')

    def test_manual_accessibility_and_tab_structure(self):
        """Verifica roles ARIA, modal accesible y contenedor de búsqueda vacía."""
        response = self.client.get(reverse('pti'))
        self.assertEqual(response.status_code, 200)

        # Semántica WAI-ARIA
        self.assertContains(response, 'role="dialog"')
        self.assertContains(response, 'aria-modal="true"')
        self.assertContains(response, 'role="tablist"')
        self.assertContains(response, 'id="manualNav"')
        self.assertContains(response, 'aria-orientation="vertical"')
        self.assertContains(response, 'role="tab"')
        self.assertContains(response, 'role="tabpanel"')
        self.assertContains(response, 'aria-selected="true"')
        self.assertContains(response, 'id="manualSearchEmpty"')
        self.assertContains(response, 'id="manualSearchClear"')
        self.assertContains(response, 'aria-label="Limpiar búsqueda"')

    def test_manual_ventana_uva_and_citrico_individual_buttons(self):
        """Verifica que las pantallas de Uva y Cítrico detallen cada botón por separado."""
        response = self.client.get(reverse('ventana_citrico'))
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, 'id="manual-comparar-etiquetas"')
        self.assertContains(response, 'id="manual-uva-preparar"')
        self.assertContains(response, 'id="manual-uva-campos"')
        self.assertContains(response, 'id="manual-uva-origen"')
        self.assertContains(response, 'Sin SdP disponible')
        self.assertContains(response, 'id="manual-citrico-generar"')
        self.assertContains(response, 'id="manual-citrico-campos"')
        self.assertContains(response, 'id="manual-citrico-lote-fecha-linea"')
        self.assertContains(response, 'id="manual-citrico-codigos-origen"')
        self.assertContains(response, 'DD-MM-AAAA')
        self.assertContains(response, 'Generar Ventana')

    def test_unauthenticated_user_cannot_view_manual(self):
        """Verifica que un usuario no autenticado sea redirigido y no tenga acceso al manual."""
        anon_client = Client()
        response = anon_client.get(reverse('pti'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/vistas/login/', response.headers.get('Location', ''))

    def test_manual_uses_plain_language_for_portal_and_pti_cases(self):
        """Comprueba el lenguaje cotidiano del portal y los casos de PTI."""
        import re
        response = self.client.get(reverse('menu_principal'))
        html = response.content.decode('utf-8')
        # Extraer únicamente el bloque del manual HTML (antes de la lógica JS)
        manual_match = re.search(r'<div id="portalManualOverlay".*?<script>', html, re.DOTALL)
        self.assertIsNotNone(manual_match)
        manual_html = manual_match.group(0)
        # Quitar comentarios HTML
        manual_text = re.sub(r'<!--.*?-->', '', manual_html, flags=re.DOTALL)
        manual_text = re.sub(r'<[^>]+>', ' ', manual_text)

        forbidden_terms = [
            'base de datos', 'insert', 'update', 'delete', 'foreign key', 'clave foránea',
            'claves foráneas', 'websocket', 'payload', 'registro huérfano', 'relación intermedia',
            'tabla intermedia', 'sesión antigua', 'borra el registro', 'módulo', 'modulo',
            'motor c#', 'renderizar', 'al mismo segundo', 'crear e imprimir',
            'presiona enter', 'copiar la etiqueta',
            'sobre del generador', 'cerrar y volver a abrir el programa'
        ]
        for term in forbidden_terms:
            with self.subTest(term=term):
                self.assertNotIn(term.lower(), manual_text.lower())
        self.assertContains(response, 'Generar PTI 80x65', count=1)


class PTIPreviewViewTests(TestCase):
    """
    Suite de pruebas integrales para el endpoint pti_preview_png y la conexión con el motor C#.
    Verifica autenticación, respuesta PNG válida, fallback transparente en caso de error o timeout,
    y ejecución oficial de renderizado.
    """

    def setUp(self):
        self.user = User.objects.create_user(username='test_operator', password='test_password123')
        self.client = Client()
        self.client.login(username='test_operator', password='test_password123')
        self.anon_client = Client()
        self.url = reverse('pti_preview_png')

    def test_unauthenticated_redirect_302(self):
        """Verifica que un usuario no autenticado sea redirigido con código 302 a login."""
        response = self.anon_client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/vistas/login/', response.headers.get('Location', ''))

    def test_authenticated_preview_returns_200_valid_png(self):
        """Verifica que un usuario autenticado reciba 200 OK con Content-Type image/png y cabecera PNG válida."""
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertTrue(response.content.startswith(b'\x89PNG'), "La respuesta debe ser una imagen PNG válida")

    def test_authenticated_preview_with_query_params(self):
        """Verifica el endpoint con parámetros completos de consulta (cadenas directas)."""
        params = {
            'productor': 'Maitencillo (CSG 106958)',
            'especie': 'UVAS DE MESA',
            'variedad': 'AUTUMN CRISP',
            'variedad_imprime': 'AUTUMN CRISP',
            'peso': '8.2 kg',
            'gtin': '07808771800010',
            'lote': '1001',
            'sdp': '01',
            'calibre': 'XL',
            'tipo_embalaje': 'CLAMSHELL',
            'fecha_agricola': '0119',
            'linea': '01',
            '_t': '123456789'
        }
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertTrue(response.content.startswith(b'\x89PNG'))

    def test_csharp_execution_success(self):
        """Verifica que cuando el motor C# genera la imagen con éxito, la vista retorne sus bytes directamente."""
        fake_csharp_png = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR_csharp_test_image_bytes'
        with patch('vistas.views.render_pti_csharp', return_value=fake_csharp_png) as mock_render:
            response = self.client.get(self.url, {'gtin': '07808771800010'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'image/png')
            self.assertEqual(response.content, fake_csharp_png)
            mock_render.assert_called_once()

    def test_csharp_timeout_graceful_fallback(self):
        """Verifica que ante un TimeoutExpired de C#, la vista haga fallback seguro a Pillow sin error 500."""
        import subprocess
        from vistas.csharp_pti_renderer import render_pti_csharp

        # 1. Probar el helper csharp_pti_renderer ante timeout
        with patch('subprocess.run', side_effect=subprocess.TimeoutExpired(cmd='render', timeout=5.0)):
            res = render_pti_csharp({'gtin': '07808771800010'})
            self.assertIsNone(res, "render_pti_csharp debe retornar None en caso de timeout")

        # 2. Probar que la vista maneje None y haga fallback a Pillow
        with patch('vistas.views.render_pti_csharp', return_value=None):
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'image/png')
            self.assertTrue(response.content.startswith(b'\x89PNG'))

    def test_csharp_nonzero_returncode_graceful_fallback(self):
        """Verifica que si C# retorna código distinto de 0, se capture limpiamente y se use fallback a Pillow."""
        import subprocess
        from vistas.csharp_pti_renderer import render_pti_csharp

        # 1. Probar el helper csharp_pti_renderer con returncode != 0
        mock_proc = subprocess.CompletedProcess(
            args=['exe', '--render-pti'],
            returncode=1,
            stdout='',
            stderr='Argument error simulated'
        )
        with patch('subprocess.run', return_value=mock_proc):
            res = render_pti_csharp({'gtin': '07808771800010'})
            self.assertIsNone(res, "render_pti_csharp debe retornar None cuando returncode != 0")

        # 2. Probar la vista completa
        with patch('vistas.views.render_pti_csharp', return_value=None):
            response = self.client.get(self.url, {'gtin': '07808771800010'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'image/png')
            self.assertTrue(response.content.startswith(b'\x89PNG'))

    def test_csharp_real_renderer_execution(self):
        """Verifica que el renderizador C# real genere una imagen válida si el ejecutable está disponible."""
        from vistas.csharp_pti_renderer import get_pti_renderer_executable, render_pti_csharp
        exe = get_pti_renderer_executable()
        if exe:
            sample_data = {
                'especie': 'UVAS DE MESA',
                'variedad': 'AUTUMN CRISP',
                'variedad_imprime': 'AUTUMN CRISP',
                'peso': '8.2 kg',
                'ubicacion': 'Tierra Amarilla, Copiapó, Región de Atacama',
                'csg': '106958',
                'csp': 106957,
                'sdp': '01',
                'calibre': 'XL',
                'embalaje': 'CLAMSHELL',
                'ggn': 'GGN: 4049928844026',
                'gln': 'GLN: 7808771800002',
                'fecha_lote': '20-11-2026 / 1001',
                'fecha_pti': 'NOV 20',
                'codigo_bolsa': '0000000000000',
                'titulo_plu': '',
                'voice': '4512',
                'gtin': '07808771800010',
                'fecha_agricola': '0119',
            'linea': '01',
                'fecha_yymmdd': '261120',
                'lote': '1001',
            }
            png_bytes = render_pti_csharp(sample_data)
            self.assertIsNotNone(png_bytes, "El renderizado real de C# debe retornar bytes PNG")
            self.assertTrue(png_bytes.startswith(b'\x89PNG'), "El archivo generado debe comenzar con la cabecera PNG")
            self.assertGreater(len(png_bytes), 20000, "El PNG de 1280x1040 debe tener un tamaño superior a 20KB")

    def test_barra_superior_ancha_con_texto_gs1_centrado_debajo(self):
        import io
        from PIL import Image
        from vistas.csharp_pti_renderer import get_pti_renderer_executable, render_pti_csharp

        if not get_pti_renderer_executable():
            self.skipTest('Motor C# no disponible')
        casos = (
            ('17808771840220', '270205', '119072530102'),
            ('178087711834912', '261104', '106957110108'),
            ('1780877184022K', '261119', '106957301010'),
        )
        for gtin, fecha, lote in casos:
            with self.subTest(gtin=gtin):
                png = render_pti_csharp({'gtin': gtin, 'fecha_yymmdd': fecha, 'lot': lote})
                self.assertIsNotNone(png)
                with Image.open(io.BytesIO(png)) as imagen:
                    tinta = imagen.convert('L').point(lambda pixel: 255 if pixel < 128 else 0)
                    barras = tinta.crop((0, 0, imagen.width, 138))
                    izquierda, arriba, derecha, abajo = barras.getbbox()
                    ancho_barras = derecha - izquierda
                    self.assertGreaterEqual(ancho_barras, imagen.width * 0.79)
                    self.assertGreaterEqual(min(izquierda, imagen.width - derecha), 40)
                    self.assertEqual(abajo - arriba, 120)

                    texto = tinta.crop((0, 138, imagen.width, 178))
                    izq_texto, arriba_texto, der_texto, abajo_texto = texto.getbbox()
                    self.assertAlmostEqual((izq_texto + der_texto) / 2, (izquierda + derecha) / 2, delta=1)
                    self.assertAlmostEqual((der_texto - izq_texto) / ancho_barras, 0.95, delta=0.01)
                    self.assertGreaterEqual(abajo_texto - arriba_texto, 33)

    def test_productor_lookup_with_composite_string(self):
        """Verifica que strings compuestos oficiales de Agrícola Vicuña tipo 'Maitencillo (CSG 106958)' retornen 200 PNG sin FieldError."""
        from etiquetasapp.models import Productor
        Productor.objects.get_or_create(dato='MAITENCILLO', defaults={'CSG': '106958', 'activo': True})
        Productor.objects.get_or_create(dato='HUANCARA', defaults={'CSG': '106957', 'activo': True})

        # Caso 1: Cadena compuesta oficial de Maitencillo en el modal de pti.html
        response = self.client.get(self.url, {'productor': 'Maitencillo (CSG 106958)'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertTrue(response.content.startswith(b'\x89PNG'))

        # Caso 2: Cadena compuesta oficial de Huancara
        response_huancara = self.client.get(self.url, {'productor': 'Huancara (CSG 106957)'})
        self.assertEqual(response_huancara.status_code, 200)
        self.assertEqual(response_huancara['Content-Type'], 'image/png')
        self.assertTrue(response_huancara.content.startswith(b'\x89PNG'))

        # Caso 3: Búsqueda directa por CSG oficial
        response_csg = self.client.get(self.url, {'productor': '106958'})
        self.assertEqual(response_csg.status_code, 200)
        self.assertTrue(response_csg.content.startswith(b'\x89PNG'))

    def test_explicit_missing_exe_triggers_pillow_fallback(self):
        """Verifica que si PTI_RENDERER_EXE apunta a un archivo inexistente, active el fallback a Pillow (640x520) sin fall-through."""
        from PIL import Image
        import io
        from vistas.csharp_pti_renderer import get_pti_renderer_executable
        from django.test import override_settings

        with override_settings(PTI_RENDERER_EXE='non_existent_binary.exe'):
            # 1. El resolver debe retornar None de forma determinista
            resolved = get_pti_renderer_executable()
            self.assertIsNone(resolved, "get_pti_renderer_executable debe ser None ante ruta inexistente explícita")

            # 2. La vista debe retornar 200 PNG generado por Pillow (640x520)
            response = self.client.get(self.url, {'gtin': '07808771800010'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'image/png')
            self.assertTrue(response.content.startswith(b'\x89PNG'))

            img = Image.open(io.BytesIO(response.content))
            self.assertEqual(img.size, (640, 520), "El fallback de Pillow debe tener dimensiones estándar 640x520")

    def test_motor_pti_local_resolution(self):
        """Comprueba que el motor compilado del portal se resuelve y genera un PNG."""
        from django.conf import settings
        from django.test import override_settings
        from vistas.csharp_pti_renderer import get_pti_renderer_executable, render_pti_csharp

        motor = settings.BASE_DIR / 'motor_pti' / 'bin' / 'MotorPti.exe'
        if not motor.is_file():
            self.skipTest('Compila motor_pti/MotorPti.csproj en motor_pti/bin.')

        with override_settings(PTI_RENDERER_EXE=None):
            resolved = get_pti_renderer_executable()
            self.assertEqual(resolved, str(motor.resolve()))

            sample_data = {
                'especie': 'UVAS DE MESA',
                'variedad': 'AUTUMN CRISP',
                'variedad_imprime': 'AUTUMN CRISP',
                'peso': '8.2 kg',
                'ubicacion': 'Tierra Amarilla, Copiapó, Región de Atacama',
                'csg': '106958',
                'csp': 106957,
                'sdp': '01',
                'calibre': 'XL',
                'embalaje': 'CLAMSHELL',
                'ggn': 'GGN: 4049928844026',
                'gln': 'GLN: 7808771800002',
                'fecha_lote': '20-11-2026 / 1001',
                'fecha_pti': 'NOV 20',
                'codigo_bolsa': '0000000000000',
                'titulo_plu': '',
                'voice': '4512',
                'gtin': '07808771800010',
                'fecha_agricola': '0119',
                'linea': '01',
                'fecha_yymmdd': '261120',
                'lote': '1001',
            }
            png_bytes = render_pti_csharp(sample_data)
            self.assertIsNotNone(png_bytes)
            self.assertTrue(png_bytes.startswith(b'\x89PNG'))
            self.assertGreater(len(png_bytes), 20000)

