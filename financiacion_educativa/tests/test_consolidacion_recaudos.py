"""FUN-GOV-01. Only generated contracts, files, bank movements and test users."""
from datetime import date
from decimal import Decimal as D
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from financiacion_educativa.dashboards.operaciones.reporte_recaudos import construir_tablero
from financiacion_educativa.models import OutboxCorreoEducativo
from financiacion_educativa.models_gobernanza_libro import EventoAlcanceLibro, PropuestaPoliticaLibro
from financiacion_educativa.models_libro import MovimientoLibroEducativo as Movimiento
from financiacion_educativa.models_recaudos import ConciliacionRecaudoEducativo as Ingreso, VinculoReporteIngreso
from financiacion_educativa.services import gobernanza_libro as gov, libro_pagos as libro, recaudos
from financiacion_educativa.services.aplicacion_cuotas import previsualizar_cuota
from financiacion_educativa.services.seguimiento_cartera import reportes_abiertos
from .piloto_libro_helpers import preparar_control_prueba
from .test_ingreso_operaciones import DatosIngresoOperaciones
from . import test_recaudos_breb as base
from .test_recaudos_breb import AISLAMIENTO


DIA1 = date(2026, 12, 1)
DIA2 = date(2026, 12, 11)
QA = dict(AISLAMIENTO, FINANCIACION_EDUCATIVA_LIBRO_ORDINARIO=True,
          FINANCIACION_EDUCATIVA_LIBRO_ENABLED=True)


class Escenario(DatosIngresoOperaciones):
    def setUp(self):
        self.reloj = patch('django.utils.timezone.localdate', return_value=date(2026, 12, 15))
        self.reloj.start()
        self.addCleanup(self.reloj.stop)
        super().setUp()
        preparar_control_prueba()
        self.politica = gov.configurar_directamente(
            actor=self.actor, version='QA-1', vigente_desde=DIA1, confirmar=True)

    def previa(self, ingreso, importe=None, modo='PARTIAL'):
        return libro.preparar_preview(ingreso_id=ingreso.pk, importe=importe, actor=self.actor,
                                      modo=modo, politica_id=self.politica.pk)

    def datos_post(self, ingreso, importe=None, modo='PARTIAL'):
        _, token = self.previa(ingreso, importe, modo)
        return dict(ingreso_id=ingreso.pk, actor=self.actor, token=token, clave=uuid4(),
                    confirmar=True, motivo='QA operación verificada')

    def abonar(self, ingreso, importe=None, modo='PARTIAL'):
        return libro.contabilizar(**self.datos_post(ingreso, importe, modo))

    def compensacion(self, m):
        _, token = libro.preparar_compensacion(movimiento_id=m.pk, actor=self.actor)
        return dict(movimiento_id=m.pk, actor=self.actor, token=token, clave=uuid4(),
                    motivo='QA corregir aplicación', secuencia_esperada=m.secuencia)


@override_settings(**QA)
class ConsolidacionTests(Escenario, TestCase):
    def test_dos_tramos_jowalth(self):
        with patch('django.utils.timezone.localdate', return_value=date(2026, 10, 29)):
            solicitud, foto, _, _ = self.contrato('QA-JOW-DOS-TRAMOS', plazo_meses=6, valor_plan=D('1200000'))
        q1, q2 = foto.cuotas.order_by('numero')[:2]
        self.assertEqual((foto.capital_financiado, q1.capital, q1.interes, q1.valor_cuota),
                         (1371253, 222894, 13713, 236607))
        segundo, _ = self.registrar(solicitud_id=solicitud.pk, monto='200000', fecha=DIA2)
        primero, _ = self.registrar(solicitud_id=solicitud.pk, monto='36607', fecha=DIA1,
                                   clave=uuid4(), referencia='QA-JOW-1', evidencia_id=self.evidencia().pk)
        ingresos = Ingreso.objects.filter(reporte__solicitud=solicitud)
        originales = list(ingresos.order_by('pk').values())
        antes = list(foto.cuotas.order_by('numero').values())
        avisos = OutboxCorreoEducativo.objects.count()
        datos = self.datos_post(primero)
        a = libro.contabilizar(**datos)
        self.assertEqual(libro.contabilizar(**datos).pk, a.pk)
        self.assertEqual((a.intereses, a.capital, a.fecha_bancaria), (13713, 22894, DIA1))
        self.assertEqual(libro.resumen_vigente(foto, DIA1)['restante'], 200000)
        from financiacion_educativa.web.portal_estudiante import calendario_del_portal
        from financiacion_educativa.dashboards.operaciones.seguimiento import cuotas_seguimiento, resumen
        self.assertEqual(calendario_del_portal(foto)['primera_cuota_pendiente']['valor_cuota'], 200000)
        self.assertEqual(resumen(cuotas_seguimiento({}, DIA1).filter(fotografia=foto, numero=1))['importe'], 200000)
        self.assertEqual(libro.anotar_ingresos(ingresos).get(pk=segundo.pk).disponible_libro, 200000)
        self.assertFalse(segundo.movimientos_libro.exists())
        b = self.abonar(segundo)
        self.assertEqual((b.intereses, b.capital, b.fecha_bancaria), (0, 200000, DIA2))
        saldo = libro.resumen_vigente(foto, DIA2)
        self.assertEqual((D(saldo['capital']), saldo['saldo'], saldo['restante']), (1148359, 1183039, q2.valor_cuota))
        self.assertEqual(saldo['primera']['cuota'], str(q2.pk))
        self.assertTrue(libro.anotar_cuotas(foto.cuotas.all()).get(numero=1).cubierta_libro)
        self.assertEqual(libro.resumen_ingresos(ingresos),
                         dict(recibido=236607, capital=222894, intereses=13713, sin_destino=0))
        tot = construir_tablero(ingresos, {'estado': 'CONFIRMED'})['totales']
        self.assertEqual((tot['aplicados'], tot['pendientes'], tot['cantidad_confirmados']), (236607, 0, 2))
        self.assertEqual(list(ingresos.order_by('pk').values()), originales)
        self.assertEqual(list(foto.cuotas.order_by('numero').values()), antes)
        self.assertEqual(OutboxCorreoEducativo.objects.count(), avisos + 2)
        nuevos = OutboxCorreoEducativo.objects.filter(solicitud=solicitud, codigo_mensaje='BREB_PAYMENT_APPLIED')
        self.assertCountEqual(nuevos.values_list('clave_idempotencia', 'reporte_recaudo_id', 'intentos'), [
            (f'breb:libro:{a.pk}', primero.reporte_id, 0),
            (f'breb:libro:{b.pk}', segundo.reporte_id, 0),
        ])
        self.client.force_login(self.actor)
        resp = self.client.get(reverse('financiacion_educativa_web:operaciones:seguimiento-detalle', args=[solicitud.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['saldo_actual'], libro.resumen_vigente(foto, timezone.localdate()))

    def test_importes_parciales_reintento_y_compensacion_admin(self):
        ingreso, _ = self.registrar()
        uno = self.abonar(ingreso, '0.01')
        self.assertEqual((uno.intereses, uno.capital), (D('.01'), 0))
        self.assertEqual(uno.estado_despues['gobernanza']['autorizacion'], 'SUPERUSER')
        self.assertIsNone(uno.estado_despues['gobernanza']['alcance_id'])
        for invalido in ('0', '-1', '0.001', 'NaN', ingreso.monto_recibido):
            with self.subTest(invalido=invalido), self.assertRaises(ValidationError):
                self.previa(ingreso, invalido)
        datos = self.datos_post(ingreso, ingreso.monto_recibido-D('.01'), 'FULL')
        dos = libro.contabilizar(**datos)
        self.assertEqual(libro.contabilizar(**datos).pk, dos.pk)
        self.assertEqual(uno.intereses+dos.intereses, self.cuota.interes)
        self.assertEqual(dos.capital, self.cuota.capital)
        with self.assertRaises(ValidationError):
            self.compensacion(uno)
        correccion = self.compensacion(dos)
        c = libro.compensar(**correccion)
        self.assertEqual(libro.compensar(**correccion).pk, c.pk)
        self.assertEqual(libro.resumen_ingresos(Ingreso.objects.all())['sin_destino'], dos.importe)
        self.assertEqual(Movimiento.objects.count(), 3)
        self.assertFalse(EventoAlcanceLibro.objects.exists())

    def test_reporte_tardio_sin_duplicar_dinero_ni_notificar(self):
        ingreso, _ = self.registrar()
        self.abonar(ingreso, '1000')
        r, _ = self.reportar(monto=ingreso.monto_recibido)
        datos = dict(reporte_id=r.pk, actor=self.actor, ingreso_id=ingreso.pk, motivo='QA cotejado')
        with self.assertRaises(ValidationError):
            recaudos.vincular_reporte(**datos)
        self.escanear(r.comprobante_id)
        correos = OutboxCorreoEducativo.objects.count()
        v, repetido = recaudos.vincular_reporte(**datos)
        self.assertFalse(repetido)
        self.assertEqual(recaudos.vincular_reporte(**datos), (v, True))
        with self.assertRaises(ValidationError):
            recaudos.confirmar_recaudo(**self.datos_confirmacion(r, self.banco, referencia='OTRO'))
        with self.assertRaises(ValidationError):
            recaudos.rechazar_reporte(reporte_id=r.pk, actor=self.actor, motivo='Intento')
        self.assertNotIn(r, reportes_abiertos(self.fotografia))
        self.assertEqual((Ingreso.objects.count(), Movimiento.objects.count(), VinculoReporteIngreso.objects.count()), (1, 1, 1))
        self.assertEqual(OutboxCorreoEducativo.objects.count(), correos)
        self.assertEqual(libro.resumen_ingresos(Ingreso.objects.all())['sin_destino'], ingreso.monto_recibido-1000)
        self.client.force_login(self.pagador)
        self.assertContains(self.client.get(reverse('financiacion_educativa_web:reporte-pago',
            args=[self.solicitud.pk, r.pk])), 'Reporte asociado')

    def test_coincidencias_son_avisos_no_fusiones(self):
        r, _ = self.reportar(monto=self.cuota.valor_cuota)
        otro, _ = self.reportar(monto=self.cuota.valor_cuota)
        self.client.force_login(self.actor)
        self.assertContains(self.client.get(self.url_registro()), 'Revisar reporte')
        self.assertContains(self.client.get(reverse('financiacion_educativa_web:operaciones:recaudo-detalle',
            args=[otro.pk])), 'mismo archivo')
        self.escanear(r.comprobante_id)
        original, _ = recaudos.confirmar_recaudo(**self.datos_confirmacion(r, self.banco, referencia='OPS-BANK-001'))
        self.assertEqual(self.registrar(), (original, True))
        with self.assertRaises(ValidationError):
            self.registrar(monto='1', clave=uuid4())
        self.registrar(referencia='OPS-BANK-002', clave=uuid4())
        self.assertEqual(Ingreso.objects.count(), 2)

    def test_admin_directo_no_simula_revision_y_respeta_vigencias(self):
        self.assertFalse(PropuestaPoliticaLibro.objects.exists())
        self.assertFalse(EventoAlcanceLibro.objects.exists())
        self.assertEqual(self.politica.reglas['imputacion'], 'INTEREST_FIRST')
        segunda = gov.configurar_directamente(actor=self.actor, version='QA-2', vigente_desde=DIA2, confirmar=True)
        self.assertEqual(gov.resolver_politica(self.institucion.pk, DIA1), self.politica)
        self.assertEqual(gov.resolver_politica(self.otra.pk, DIA2), segunda)
        excepcion = gov.configurar_directamente(actor=self.actor, version='QA-X', vigente_desde=DIA2,
            confirmar=True, institucion_id=self.otra.pk, modalidad='FULL_CONTRACTUAL', max_cuotas_vencidas=1)
        self.assertEqual(gov.resolver_politica(self.otra.pk, DIA2), excepcion)
        self.assertEqual(gov.resolver_politica(self.institucion.pk, DIA2), segunda)
        with self.assertRaises(ValidationError):
            gov.configurar_directamente(actor=self.actor, version='QA-3', vigente_desde=DIA2, confirmar=True)
        with self.settings(DEPLOYMENT_ENVIRONMENT='production'), self.assertRaises(ValidationError):
            gov.resolver_politica(self.institucion.pk, DIA2)

    def test_postgresql_rechaza_sobregiro_aun_con_cabecera_cuadrada(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Restricción física de PostgreSQL')
        ingreso, _ = self.registrar()
        m = self.abonar(ingreso)
        m.pk, m.clave, m.secuencia = uuid4(), uuid4(), 2
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.save_base(raw=True, force_insert=True)
        self.assertEqual(Movimiento.objects.count(), 1)

    def test_reproyecciones_mismo_dia_conservan_dias_restantes(self):
        from datetime import timedelta
        estado = libro.estado_libro(self.fotografia)
        dia = self.fotografia.fecha_inicio_plan + timedelta(days=12)

        def calcular(origen, monto):
            return libro.calcular_distribucion(foto=self.fotografia, estado=origen,
                recibido=D(monto), fecha=dia, modo='PRINCIPAL', reglas=self.politica.reglas)

        unico = calcular(estado, '400000')
        primero = calcular(estado, '250000')
        segundo = calcular(primero['despues'], '150000')
        self.assertGreater(D(primero['intereses']), 0)
        self.assertEqual(D(segundo['intereses']), 0)
        self.assertEqual(unico['despues']['plan'], segundo['despues']['plan'])

    def test_abono_y_liquidacion_mismo_dia_sin_repetir_causacion(self):
        ingreso, _ = self.registrar(monto='2000000')
        m = self.abonar(ingreso, '400000', 'PRINCIPAL')
        proyeccion = m.estado_despues['plan']
        suma = sum(D(q['capital']) for q in proyeccion)
        self.assertEqual(suma, self.fotografia.capital_financiado - m.capital)
        total = self.abonar(ingreso, modo='PAYOFF')
        self.assertEqual(total.intereses, 0)
        self.assertEqual(total.capital, suma)
        self.assertEqual(total.estado_despues['plan'], [])
        self.assertEqual(libro.resumen_ingresos(Ingreso.objects.all())['sin_destino'],
                         ingreso.monto_recibido - self.fotografia.capital_financiado - m.intereses)

    def test_anticipo_cubierto_conserva_limite_y_no_suma_interes_futuro_al_liquidar(self):
        ingreso, _ = self.registrar(monto='2000000')
        self.abonar(ingreso, self.cuota.valor_cuota, 'FULL')
        with self.assertRaises(ValidationError) as error:
            self.previa(ingreso, modo='PAYOFF')
        self.assertEqual(error.exception.code, 'PREPAID_INTEREST_REVIEW_REQUIRED')
        saldo = libro.estado_libro(self.fotografia)
        z = libro.calcular_distribucion(foto=self.fotografia, estado=saldo, recibido=saldo['capital'],
            fecha=self.cuota.fecha_vencimiento, modo='PAYOFF', reglas=self.politica.reglas)
        self.assertEqual(D(z['intereses']), 0)
        self.assertGreater(D(z['intereses_futuros_excluidos']), 0)

    def test_ui_directa_e_importe_con_previa_caducada_por_otro_tramo(self):
        self.client.force_login(self.actor)
        url = reverse('financiacion_educativa_web:operaciones:politicas-libro')
        self.assertContains(self.client.get(url), 'Administración directa')
        respuesta = self.client.post(url, {'accion':'DIRECTA', 'directa-version':'QA-V2',
            'directa-vigente_desde':'2026-12-11', 'directa-modalidad':'PARTIAL', 'directa-confirmar':'on'})
        self.assertRedirects(respuesta, url)
        self.politica = gov.resolver_politica(self.institucion.pk, DIA2)
        ingreso, _ = self.registrar()
        url = reverse('financiacion_educativa_web:operaciones:libro-preview', args=[ingreso.pk])
        previo = self.client.get(url, dict(politica=self.politica.pk, modo='PARTIAL', importe='123.45'))
        self.assertContains(previo, 'Importe seleccionado')
        datos = dict(previo.context['confirmacion'].initial, motivo='Ensayo', confirmar='on')
        self.assertFalse(Movimiento.objects.exists())
        self.abonar(ingreso, '1.30')
        self.assertContains(self.client.post(url, datos), 'cambio')
        self.assertEqual(Movimiento.objects.count(), 1)

    def test_ingreso_legitimo_similar_exige_comparacion_en_formulario(self):
        self.client.force_login(self.actor)
        self.registrar()
        datos = self.post(referencia='REFERENCIA-DISTINTA', clave=uuid4())
        self.assertContains(self.client.post(self.url_registro(), datos), 'Posible coincidencia')
        cambiado = dict(datos, fecha=DIA2, evidencia_id=self.evidencia().pk)
        self.assertContains(self.client.post(self.url_registro(), cambiado), 'Posible coincidencia')
        self.assertEqual(Ingreso.objects.count(), 1)
        self.assertEqual(self.client.post(self.url_registro(), dict(datos, revisado='on')).status_code, 302)
        self.assertEqual(Ingreso.objects.count(), 2)

    def test_asociacion_exige_permiso_y_version_sin_revelar_otro_ingreso(self):
        otra, _, _, _ = self.contrato('QA-OTRA', self.otra)
        ingreso, _ = self.registrar(solicitud_id=otra.pk)
        r, _ = self.reportar()
        self.escanear(r.comprobante_id)
        datos = dict(reporte_id=r.pk, ingreso_id=ingreso.pk, motivo='QA')
        with self.assertRaises(PermissionDenied):
            recaudos.vincular_reporte(actor=self.pagador, **datos)
        with self.assertRaises(ValidationError):
            recaudos.vincular_reporte(actor=self.actor, **datos)
        self.assertFalse(VinculoReporteIngreso.objects.exists())

    def test_apagado_y_manipulacion(self):
        ingreso, _ = self.registrar()
        datos = self.datos_post(ingreso)
        with self.settings(FINANCIACION_EDUCATIVA_LIBRO_ENABLED=False), self.assertRaises(ValidationError):
            libro.contabilizar(**datos)
        with self.assertRaises(ValidationError):
            previsualizar_cuota(ingreso.reporte)
        self.client.force_login(self.pagador)
        url = reverse('financiacion_educativa_web:operaciones:politicas-libro')
        self.assertEqual(self.client.post(url, {'accion':'DIRECTA'}).status_code, 403)
        with self.assertRaises(PermissionDenied):
            gov.configurar_directamente(actor=self.pagador, version='X', vigente_desde=DIA2, confirmar=True)
        self.actor.is_active = False
        self.actor.save(update_fields=['is_active'])
        with self.assertRaises(PermissionDenied):
            libro.contabilizar(**datos)
        self.assertFalse(Movimiento.objects.exists())


@override_settings(**QA)
class ConcurrenciaConsolidacionTests(Escenario, TransactionTestCase):
    paralelos = base.ConcurrenciaRecaudosTests.paralelos

    @skipUnlessDBFeature('has_select_for_update')
    def test_dos_importes_compiten_por_el_disponible(self):
        ingreso, _ = self.registrar()
        datos = self.datos_post(ingreso, ingreso.monto_recibido-1)
        otro = self.datos_post(ingreso, ingreso.monto_recibido-2)
        hechos, errores = self.paralelos([lambda: libro.contabilizar(**datos), lambda: libro.contabilizar(**otro)])
        self.assertEqual(len(hechos), 1)
        self.assertEqual(len(errores), 1)
        self.assertIsInstance(errores[0], ValidationError)
        self.assertEqual(Movimiento.objects.count(), 1)
        self.assertGreater(libro.resumen_ingresos(Ingreso.objects.all())['sin_destino'], 0)
