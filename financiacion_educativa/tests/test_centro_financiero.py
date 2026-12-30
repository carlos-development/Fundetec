import re
from decimal import Decimal
from urllib.parse import urlencode
from uuid import uuid4

from django.test import TestCase, override_settings
from django.urls import reverse

from financiacion_educativa.dashboards.operaciones.navegacion_financiera import navegacion
from financiacion_educativa.dashboards.operaciones.permissions import PERMISO_ACCESO
from financiacion_educativa.services.recaudos import PERMISO_CONSULTAR
from .test_consolidacion_recaudos import Escenario, QA


@override_settings(**QA)
class CentroTests(Escenario, TestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse('financiacion_educativa_web:operaciones:centro-financiero')
        self.client.force_login(self.actor)

    def test_lectura_y_registro_separados(self):
        self.client.force_login(self.operador([PERMISO_ACCESO]))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.operador([PERMISO_ACCESO, PERMISO_CONSULTAR]))
        self.assertNotContains(self.client.get(self.url, {'registrar': '1'}), 'Registrar ingreso')
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_movimiento_parcial_y_compensacion_en_cuadre(self):
        from financiacion_educativa.services import libro_pagos
        ingreso, _ = self.registrar(monto='10000')
        movimiento = self.abonar(ingreso, '2500.43')
        for vista in ('resumen', 'movimientos', 'bandejas', 'tesoreria', 'reparto'):
            with self.subTest(vista=vista):
                r = self.client.get(self.url, {'vista': vista, 'detalle': ingreso.reporte_id})
                self.assertContains(r, 'Aplicado parcialmente')
                self.assertTrue(r.context['cuadre'])
                self.assertEqual(r.context['totales']['pendientes'], Decimal('7499.57'))
        libro_pagos.compensar(**self.compensacion(movimiento))
        r = self.client.get(self.url, {'vista': 'tesoreria'})
        self.assertContains(r, 'Compensado')
        self.assertEqual(r.context['totales']['pendientes'], 10000)
        self.assertEqual(sum(b['aplicado'] for b in r.context['barras']), 0)

    def test_cohorte_exportacion_y_detalle(self):
        ingreso, _ = self.registrar()
        filtros = dict(institucion=self.otra.pk)
        self.assertNotContains(self.client.get(self.url, {**filtros, 'csv': 1}), 'REC-SINTETICO')
        self.assertContains(self.client.get(self.url, {'csv': 1}), 'REC-SINTETICO')
        self.assertEqual(self.client.get(self.url, {**filtros, 'detalle': ingreso.reporte_id}).status_code, 404)
        self.assertEqual(self.client.get(self.url, {'detalle': uuid4()}).status_code, 404)
        self.assertEqual(self.client.get(self.url, {'desde': '2026-12-20', 'hasta': '2026-12-19'}).status_code, 400)

    def test_reporte_no_incrementa_ingresos(self):
        self.reportar()
        r = self.client.get(self.url)
        self.assertEqual(r.context['pendientes']['cuantos'], 1)
        self.assertEqual(r.context['pendientes']['seguros'], 0)
        self.assertEqual(r.context['totales']['confirmados'], 0)

    def test_solo_ultimo_escaneo_limpio_pasa_a_conciliar(self):
        reporte, _ = self.reportar()
        self.escanear(reporte.comprobante_id)
        r = self.client.get(self.url, {'vista': 'bandejas'})
        self.assertEqual(r.context['pendientes']['seguros'], 1)
        self.assertContains(r, 'Reportado')
        self.assertEqual(r.context['totales']['confirmados'], 0)

    def test_reparto_por_ingreso_y_saldo_comercial(self):
        from financiacion_educativa.models_reparto_intereses import ConvenioRepartoInteresEducativo
        from .test_consolidacion_recaudos import DIA1
        ingreso, _ = self.registrar()
        self.abonar(ingreso)
        params = {'vista': 'reparto', 'detalle': ingreso.reporte_id}
        self.assertContains(self.client.get(self.url, params), 'Sin política aprobada')
        ConvenioRepartoInteresEducativo.objects.create(
            institucion=self.institucion, version='QA-01', vigente_desde=DIA1,
            porcentaje_aprobado=Decimal('80'), recuperar_valor_programa=True,
            aprobado_por=self.actor, referencia_aprobacion='Solo pruebas')
        r = self.client.get(self.url, params)
        self.assertEqual(r.context['distribucion_periodo'].total, ingreso.monto_recibido)
        self.assertEqual(r.context['detalle'].ingreso.distribucion.total, ingreso.monto_recibido)
        self.assertContains(r, 'Capital pendiente del crédito')

    def test_obligacion_con_movimiento_enlaza_su_libro(self):
        ingreso, _ = self.registrar()
        self.abonar(ingreso)
        prefijo = 'financiacion_educativa_web:operaciones:'
        r = self.client.get(reverse(prefijo + 'obligacion-detalle', args=[self.solicitud.pk]))
        self.assertContains(r, reverse(prefijo + 'libro-ingreso', args=[ingreso.pk]))

    def test_vista_previa_conserva_origen_firmado_y_no_contabiliza(self):
        ingreso, _ = self.registrar()
        params = {'vista': 'movimientos', 'detalle': str(ingreso.reporte_id), 'q': 'REC', 'page': '1'}
        pagina = self.client.get(self.url, {**params, 'next': 'https://example.org/'})
        token = navegacion(pagina.wsgi_request)['token']
        destino = reverse('financiacion_educativa_web:operaciones:libro-preview', args=[ingreso.pk])
        for extra in ({}, {'modo': 'PARTIAL', 'importe': '-1'}):
            r = self.client.get(destino, {'cf': token, **extra})
            self.assertContains(r, 'class="shell"')
            self.assertContains(r, 'Volver al movimiento')
            self.assertURLEqual(navegacion(r.wsgi_request)['volver'], self.url + '?' + urlencode(params))
        r = self.client.get(destino, {'cf': token + 'X', 'next': '//example.org'})
        self.assertEqual(navegacion(r.wsgi_request)['volver'], self.url)
        self.assertFalse(ingreso.movimientos_libro.exists())

    def test_contexto_no_es_transferible_entre_operadores(self):
        req = self.client.get(self.url, {'vista': 'tesoreria'}).wsgi_request
        token = navegacion(req)['token']
        self.client.force_login(self.operador([PERMISO_ACCESO, PERMISO_CONSULTAR]))
        req = self.client.get(self.url, {'cf': token}).wsgi_request
        self.assertEqual(navegacion(req)['volver'], self.url)

    def test_subir_y_actualizar_evidencia_mantienen_la_bandeja(self):
        reporte, _ = self.reportar()
        self.escanear(reporte.comprobante_id)
        origen = self.client.get(self.url, {'vista': 'bandejas', 'detalle': reporte.pk})
        token = navegacion(origen.wsgi_request)['token']
        ns = 'financiacion_educativa_web:operaciones:'
        r = self.client.get(reverse(ns + 'recaudo-detalle', args=[reporte.pk]), {'cf': token})
        evidencia = reverse(ns + 'recaudo-evidencia', args=[reporte.pk], query={'cf': token})
        acciones = re.findall(r'formaction="([^"]+)"', r.content.decode())
        self.assertEqual(len(acciones), 2)
        for accion in acciones:
            self.assertURLEqual(accion, evidencia)

    def test_fragmento_filtra_antes_del_uuid_y_conserva_el_retorno(self):
        from unittest.mock import patch
        ingreso, _ = self.registrar()
        filtros = dict(detalle=str(ingreso.reporte_id), vista='movimientos', page='2', q='REC')
        with patch('financiacion_educativa.dashboards.operaciones.centro.construir_tablero',
                   side_effect=AssertionError('No recalcular el tablero')):
            panel = self.client.get(self.url, filtros, HTTP_X_CENTRO='panel')
        self.assertEqual(panel['X-Centro'], 'panel')
        self.assertIn('X-Centro', panel['Vary'])
        for directiva in ('private', 'no-store'):
            self.assertIn(directiva, panel['Cache-Control'])
        self.assertContains(panel, 'role="dialog"')
        self.assertNotContains(panel, '<html')
        self.assertContains(panel, '?cf=')
        for cambio in [{'institucion': self.otra.pk}, {'detalle': uuid4()}, {'detalle': 'xx'}]:
            r = self.client.get(self.url, {**filtros, **cambio}, HTTP_X_CENTRO='panel')
            self.assertEqual(r.status_code, 404)
        self.assertEqual(self.client.get(self.url, filtros, HTTP_X_CENTRO='contenido').status_code, 404)
        self.client.force_login(self.operador([PERMISO_ACCESO]))
        self.assertEqual(self.client.get(self.url, filtros, HTTP_X_CENTRO='panel').status_code, 403)
        self.client.force_login(self.operador([PERMISO_ACCESO, PERMISO_CONSULTAR]))
        self.assertEqual(self.client.get(self.url, {'registrar': 1}, HTTP_X_CENTRO='panel').status_code, 403)

    def test_contenido_parcial_conserva_errores_y_excluye_el_documento(self):
        for filtros, status in [({'vista': 'bandejas'}, 200), ({'desde': 'no-valida'}, 400)]:
            respuesta = self.client.get(self.url, filtros, HTTP_X_CENTRO='contenido')
            self.assertContains(respuesta, 'id="contenido"', status_code=status)
            self.assertNotContains(respuesta, '<html', status_code=status)
            self.assertEqual(respuesta['X-Centro'], 'contenido')

    def test_visor_autorizacion_seguridad_integridad_y_descarga_original(self):
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.core.exceptions import ValidationError
        from unittest.mock import patch

        ns = 'financiacion_educativa_web:operaciones:'
        ingreso, _ = self.registrar()
        banco = reverse(ns + 'recaudo-soporte', args=[ingreso.reporte_id])
        propio = reverse(ns + 'evidencia-propia', args=[self.banco.pk])
        for link in (banco + '?banco=1&ver=1', propio):
            response = self.client.get(link)
            self.assertEqual(response['Content-Type'], 'image/jpeg')
            self.assertIn('inline', response['Content-Disposition'])
            self.assertIn('private', response['Cache-Control'])
            self.assertIn('no-store', response['Cache-Control'])
            self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
            self.assertEqual(response['Referrer-Policy'], 'no-referrer')
            self.assertIn('sandbox', response['Content-Security-Policy'])
        for params in ({}, {'download': '1', 'ver': '1'}):
            response = self.client.get(banco, {'banco': 1, **params})
            self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(self.client.get(banco, {'ver': 1}).status_code, 404)
        with patch('financiacion_educativa.services.recaudos.leer_soporte_seguro', side_effect=ValidationError('alterado')):
            self.assertEqual(self.client.get(banco, {'ver': 1, 'banco': 1}).status_code, 404)
        buffer = BytesIO()
        Image.new('RGB', (40, 20), 'blue').save(buffer, format='PNG')
        reporte, _ = self.reportar(archivo=SimpleUploadedFile('qa.png', buffer.getvalue()))
        url = reverse(ns + 'recaudo-soporte', args=[reporte.pk])
        self.assertEqual(self.client.get(url, {'ver': 1}).status_code, 404)
        self.escanear(reporte.comprobante_id)
        vista = self.client.get(url, {'ver': 1})
        self.assertEqual(vista['Content-Type'], 'image/png')
        self.assertEqual(b''.join(vista.streaming_content), buffer.getvalue())
        with reporte.comprobante.archivo.open('wb') as archivo:
            archivo.write(b'contenido sustituido')
        self.assertEqual(self.client.get(url, {'ver': 1}).status_code, 404)
        self.client.force_login(self.pagador)
        self.assertEqual(self.client.get(banco, {'ver': 1, 'banco': 1}).status_code, 403)
        self.assertEqual(self.client.get(propio).status_code, 403)

    def test_visor_pdf_solo_rasteriza_paginas_autorizadas(self):
        from .test_recaudos_breb import pdf_sintetico

        reporte, _ = self.reportar(archivo=pdf_sintetico())
        url = reverse('financiacion_educativa_web:operaciones:recaudo-soporte', args=[reporte.pk])
        self.assertEqual(self.client.get(url, {'ver': 1, 'pagina': 1}).status_code, 404)
        self.escanear(reporte.comprobante_id)
        self.assertEqual(self.client.get(url, {'ver': 1})['Content-Type'], 'application/pdf')
        pagina = self.client.get(url, {'ver': 1, 'pagina': 1})
        self.assertEqual(pagina.status_code, 200)
        self.assertEqual(pagina['Content-Type'], 'image/png')
        self.assertEqual(pagina['X-Paginas'], '1')
        self.assertTrue(b''.join(pagina.streaming_content).startswith(b'\x89PNG'))
        for numero in ('0', '2', '21', '-1', '1.1'):
            self.assertEqual(self.client.get(url, {'ver': 1, 'pagina': numero}).status_code, 404)

    def test_tablero_mensual_conserva_contexto_y_cuadre_en_las_dos_secciones(self):
        from financiacion_educativa.services import libro_pagos

        ingreso, _ = self.registrar(monto='80000')
        movimiento = self.abonar(ingreso, '1234.56')
        ruta = reverse('financiacion_educativa_web:operaciones:tablero-recaudos')
        for estado in ('CONFIRMED', 'TO_APPLY', 'APPLIED'):
            datos = {'institucion': self.institucion.pk, 'estado': estado, 'page': 1}
            original = self.client.get(ruta, datos)
            self.assertContains(original, 'Movimientos de respaldo')
            self.assertNotContains(original, 'financiacion_educativa_tablero_recaudos.css')
            for vista in ('tesoreria', 'reparto'):
                params = dict(datos, vista=vista, bloque='mensual')
                fragmento = self.client.get(self.url, params, HTTP_X_CENTRO='contenido')
                self.assertContains(fragmento, 'Movimientos de respaldo')
                for campo in ('meses', 'total_listado', 'totales', 'querystring'):
                    self.assertEqual(fragmento.context[campo], original.context[campo])
                detalle = self.client.get(self.url, dict(params, detalle=ingreso.reporte_id))
                self.assertContains(detalle, 'role="dialog"')
                self.assertContains(detalle, 'Movimientos de respaldo')
        libro_pagos.compensar(**self.compensacion(movimiento))
        self.assertContains(self.client.get(ruta), 'Compensado')
