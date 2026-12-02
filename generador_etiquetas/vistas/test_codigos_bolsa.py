from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from etiquetasapp.codigos_bolsa import resolver_codigo_bolsa
from etiquetasapp.models import GTIN, ReglaCodigoBolsa, TipoEmbalaje, VariedadImprime, VariedadImprime_GTIN


class CodigosBolsaTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user('operador-codigos-bolsa'))
        self.gtin = GTIN.objects.create(gtin='17808771840562', cod_bolsa='7808771840565')
        self.fijo = GTIN.objects.create(gtin=self.gtin.gtin, peso_fijo=True, cod_bolsa='0761234567890')
        self.bzunf = TipoEmbalaje.objects.create(dato='BZUNF')
        self.bp = TipoEmbalaje.objects.create(dato='BP')
        self.granel = TipoEmbalaje.objects.create(dato='GRANEL')
        self.variedad = VariedadImprime.objects.create(var_interno='31', dato='IFG Sixteen - Sweet Favors™')
        self.otra = VariedadImprime.objects.create(var_interno='91', dato='Maylen®')
        self.enlace = VariedadImprime_GTIN.objects.create(gtin=self.gtin, variedad_imprime=self.variedad)
        self.enlace_fijo = VariedadImprime_GTIN.objects.create(gtin=self.fijo, variedad_imprime=self.otra)
        self.editor = reverse('pti_codigos_bolsa', args=[self.gtin.pk])

    def guardar(self, **cambios):
        return self.client.post(self.editor, {
            'tipo_embalaje': self.bzunf.pk, 'enlace_variedad': self.enlace.pk, 'codigo': '0019260000781',
            'activo': True, **cambios,
        }, content_type='application/json')

    def test_prioridad_ceros_modalidad_y_desactivacion(self):
        resumen = self.client.get(self.editor).json()
        self.assertEqual(resumen['codigo_general'], '7808771840565')
        self.assertEqual([v['id'] for v in resumen['variedades']], [self.enlace.pk])
        general = self.guardar(enlace_variedad='', codigo='0001234567890')
        self.assertEqual(general.status_code, 200)
        especifico = self.guardar().json()['reglas'][-1]
        self.assertEqual(resolver_codigo_bolsa(self.gtin, self.bzunf, self.variedad), ('0019260000781', 'variedad'))
        self.assertEqual(resolver_codigo_bolsa(self.gtin, self.bzunf, self.otra), ('0001234567890', 'embalaje'))
        self.assertEqual(resolver_codigo_bolsa(self.gtin, self.bp, self.variedad), ('7808771840565', 'gtin'))
        self.assertEqual(resolver_codigo_bolsa(self.fijo, self.bzunf, self.variedad), ('0761234567890', 'gtin'))
        self.assertEqual(resolver_codigo_bolsa(self.gtin, self.granel, self.variedad), ('', 'granel'))
        self.assertEqual(self.guardar(id=especifico['id'], activo=False).status_code, 200)
        self.assertEqual(resolver_codigo_bolsa(self.gtin, self.bzunf, self.variedad), ('0001234567890', 'embalaje'))
        self.client.logout()
        activas = self.client.get(reverse('catalogo_codigos_bolsa')).json()
        self.assertEqual([r['codigo'] for r in activas], ['0001234567890'])

    def test_rechaza_regla_duplicada_y_enlace_ajeno(self):
        primera = self.guardar()
        self.assertEqual(primera.status_code, 200)
        self.assertEqual(self.guardar(codigo='0123').status_code, 409)
        self.assertEqual(self.guardar(enlace_variedad=self.enlace_fijo.pk).status_code, 400)
        self.assertEqual(self.guardar(tipo_embalaje=self.granel.pk).status_code, 400)
        self.assertEqual(self.guardar(codigo=123).status_code, 400)
        self.assertEqual(self.guardar(codigo='0000000000000').status_code, 400)
        gestion_fija = reverse('pti_codigos_bolsa', args=[self.fijo.pk])
        self.assertEqual(self.client.post(gestion_fija, {
            'id': primera.json()['reglas'][0]['id'], 'activo': True, 'codigo': '0123',
        }, content_type='application/json').status_code, 404)
        self.assertEqual(ReglaCodigoBolsa.objects.count(), 1)

    def test_al_quitar_enlace_desaparece_excepcion_especifica(self):
        self.assertEqual(self.guardar().status_code, 200)
        self.enlace.delete()
        self.assertFalse(ReglaCodigoBolsa.objects.exists())
        self.assertEqual(resolver_codigo_bolsa(self.gtin, self.bzunf, self.variedad), ('7808771840565', 'gtin'))

    def test_lista_de_enlaces_incluye_excepciones_inactivas_y_conserva_la_modalidad(self):
        fijo = TipoEmbalaje.objects.create(dato='CL38WE', peso_fijo=True)
        ReglaCodigoBolsa.objects.create(gtin=self.fijo, tipo_embalaje=fijo, codigo='00456', activo=False)
        self.fijo.activo = False
        self.fijo.save(update_fields=['activo'])
        self.assertEqual(self.guardar().status_code, 200)

        url = reverse('pti_lista_codigos_bolsa')
        lista = self.client.get(url).json()
        self.assertEqual([(g['id'], g['peso_fijo'], g['activo']) for g in lista['gtins']], [
            (self.gtin.pk, False, True), (self.fijo.pk, True, False),
        ])
        self.assertEqual([(r['gtin_id'], r['codigo'], r['activo']) for r in lista['reglas']], [
            (self.gtin.pk, '0019260000781', True), (self.fijo.pk, '00456', False),
        ])
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_solo_admite_embalajes_disponibles_para_la_modalidad(self):
        fijo = TipoEmbalaje.objects.create(dato='CL38WE', peso_fijo=True)
        bwr = TipoEmbalaje.objects.create(dato='BWR')
        sin_bolsa = TipoEmbalaje.objects.create(dato='SIN BOLSA', omitir_codigo_bolsa=True)
        resumen_variable = self.client.get(self.editor).json()
        self.assertCountEqual([e['id'] for e in resumen_variable['embalajes']], [self.bp.pk, self.bzunf.pk])
        for embalaje in (bwr, sin_bolsa):
            self.assertEqual(self.guardar(tipo_embalaje=embalaje.pk).status_code, 400)
        ruta = reverse('pti_codigos_bolsa', args=[self.fijo.pk])
        self.assertEqual([e['id'] for e in self.client.get(ruta).json()['embalajes']], [fijo.pk])
        regla = {'activo': True, 'codigo': '00123', 'enlace_variedad': '', 'tipo_embalaje': self.bzunf.pk}
        self.assertEqual(self.client.post(ruta, regla, content_type='application/json').status_code, 400)
        regla['tipo_embalaje'] = fijo.pk
        self.assertEqual(self.client.post(ruta, regla, content_type='application/json').status_code, 200)
