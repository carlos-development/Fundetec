"""Regresiones de integridad de FUN-GOV-02 en el límite PostgreSQL."""
from uuid import uuid4
from unittest import skipUnless

from django.core.exceptions import ValidationError
from django.db import connection, IntegrityError, OperationalError, transaction
from django.test import TransactionTestCase, override_settings

from financiacion_educativa.models_gobernanza_libro import ControlPilotoLibro
from financiacion_educativa.models_libro import LineaLibroEducativo
from financiacion_educativa.models_recaudos import AplicacionCuotaEducativa, RechazoReporteRecaudoEducativo
from financiacion_educativa.services import aplicacion_cuotas as historico
from .test_consolidacion_recaudos import (
    QA, Escenario, Ingreso, Movimiento, VinculoReporteIngreso, base, gov, libro, recaudos,
)


@skipUnless(connection.vendor == 'postgresql', 'Exige disparadores y bloqueos de PostgreSQL')
@override_settings(**QA)
class IntegridadPostgresTests(Escenario, TransactionTestCase):
    paralelos = base.ConcurrenciaRecaudosTests.paralelos

    def test_actualizaciones_y_borrados_no_liberan_dinero(self):
        ingreso, _ = self.registrar()
        m = self.abonar(ingreso, '1000')
        for objeto, cambio in (
            (ingreso, 'monto_recibido=1'), (m, 'capital=0, intereses=1, importe=1'),
            (m.lineas.first(), 'importe=1'), (self.politica, "version='otra'"),
            (ingreso.reporte, 'monto_reportado=1'),
            (ingreso.evidencia_movimiento, "sha256=repeat('0',64)"),
        ):
            tabla = objeto._meta.db_table
            for sql in (f'UPDATE {tabla} SET {cambio}', f'DELETE FROM {tabla}'):
                with self.subTest(sql=sql), self.assertRaises(IntegrityError), transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute(f'{sql} WHERE id=%s', [objeto.pk])
        self.assertEqual(libro.resumen_ingresos(Ingreso.objects.all())['sin_destino'],
                         ingreso.monto_recibido - 1000)

    def test_lineas_y_cabecera_cuadran_al_commit(self):
        ingreso, _ = self.registrar()
        m = self.abonar(ingreso, '1000')
        linea = m.lineas.get()
        linea.pk = None
        with self.assertRaises(IntegrityError), transaction.atomic():
            linea.save_base(raw=True, force_insert=True)
        m.pk, m.secuencia, m.clave = uuid4(), 2, uuid4()
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.save_base(raw=True, force_insert=True)
        self.assertEqual(LineaLibroEducativo.objects.count(), 1)
        self.assertEqual(Movimiento.objects.count(), 1)

    def test_vinculo_no_admite_otro_destino_ni_rechazo(self):
        ingreso, _ = self.registrar()
        r, _ = self.reportar()
        self.escanear(r.comprobante_id)
        otra, _, _, _ = self.contrato('QA-OTRA', self.otra)
        ajeno, _ = self.registrar(solicitud_id=otra.pk, referencia='OTRA', clave=uuid4())
        with self.assertRaises(IntegrityError), transaction.atomic():
            VinculoReporteIngreso(reporte=r, ingreso=ajeno, actor=self.actor, motivo='QA').save_base(
                raw=True, force_insert=True)
        vinculo, _ = recaudos.vincular_reporte(reporte_id=r.pk, ingreso_id=ingreso.pk,
                                                actor=self.actor, motivo='Cotejo QA')
        with self.assertRaises(IntegrityError), transaction.atomic():
            RechazoReporteRecaudoEducativo.objects.create(reporte=r, actor=self.actor, motivo_publico='QA')
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute('UPDATE financiacion_educativa_vinculoreporteingreso SET ingreso_id=%s WHERE id=%s',
                               [ajeno.pk, vinculo.pk])
        self.assertEqual(VinculoReporteIngreso.objects.get().ingreso_id, ingreso.pk)

    def test_no_se_inserta_cuota_historica_sobre_libro_por_otro_ingreso(self):
        a, _ = self.registrar()
        b, _ = self.registrar(referencia='OTRO', clave=uuid4())
        self.abonar(a, '500')
        with self.assertRaises(IntegrityError), transaction.atomic():
            AplicacionCuotaEducativa(conciliacion=b, cuota=self.cuota, capital_aplicado=self.cuota.capital,
                interes_aplicado=self.cuota.interes, fecha_efectiva=b.fecha_efectiva, actor=self.actor,
                cuota_verificada=True).save_base(raw=True, force_insert=True)
        self.assertFalse(AplicacionCuotaEducativa.objects.exists())

    def test_pausa_invalida_previa_historica_y_compensacion(self):
        a, _ = self.registrar()
        with self.settings(FINANCIACION_EDUCATIVA_LIBRO_ORDINARIO=False):
            cuota, token = historico.preparar_vista_previa(reporte=a.reporte, actor=self.actor)
        with self.settings(FINANCIACION_EDUCATIVA_LIBRO_ENABLED=False), self.assertRaises(ValidationError):
            historico.aplicar_cuota(reporte_id=a.reporte_id, cuota_id=cuota.pk, actor=self.actor,
                                    vista_previa=token, confirmar_cuota=True)
        m = self.abonar(a, '100')
        datos = self.compensacion(m)
        with self.settings(FINANCIACION_EDUCATIVA_LIBRO_ENABLED=False), self.assertRaises(ValidationError):
            libro.compensar(**datos)
        self.assertEqual(Movimiento.objects.count(), 1)

    def test_dos_compensaciones_admin_solo_una_inversion(self):
        ingreso, _ = self.registrar()
        m = self.abonar(ingreso, '500')
        datos = self.compensacion(m)
        otro = dict(datos, clave=uuid4())
        hechas, errores = self.paralelos([lambda: libro.compensar(**datos), lambda: libro.compensar(**otro)])
        self.assertEqual((len(hechas), len(errores)), (1, 1))
        self.assertIsInstance(errores[0], ValidationError)
        self.assertEqual(libro.resumen_ingresos(Ingreso.objects.all())['sin_destino'], ingreso.monto_recibido)

    def test_lectores_compatibles_sin_permitir_cambio_de_reglas(self):
        from threading import Barrier
        barrera = Barrier(2, timeout=10)

        def leer():
            with transaction.atomic():
                gov.bloquear_configuracion_aplicacion(self.institucion.pk)
                barrera.wait()
                # Ambos retienen FOR SHARE. No se permite convertir el bloqueo
                # de un lector en escritura mientras el otro confirma.
                with self.assertRaises(OperationalError) as error, transaction.atomic():
                    ControlPilotoLibro.objects.select_for_update(nowait=True).get(pk=1)
                self.assertEqual(getattr(error.exception.__cause__, 'sqlstate', None) or error.exception.__cause__.pgcode, '55P03')
                barrera.wait()
                return True
        resultados, errores = self.paralelos([leer, leer])
        self.assertEqual(errores, [])
        self.assertEqual(len(resultados), 2)

    def test_aplicacion_historica_se_conserva_y_compensa_solo_lo_nuevo(self):
        primero, _ = self.registrar(proposito='INSTALLMENT')
        with self.settings(FINANCIACION_EDUCATIVA_LIBRO_ORDINARIO=False):
            cuota, token = historico.preparar_vista_previa(reporte=primero.reporte, actor=self.actor)
            app = historico.aplicar_cuota(reporte_id=primero.reporte_id, cuota_id=cuota.pk, actor=self.actor,
                                          vista_previa=token, confirmar_cuota=True)
        segundo, _ = self.registrar(referencia='SIGUIENTE', clave=uuid4())
        mov = self.abonar(segundo, '35000.25')
        self.assertEqual(mov.estado_antes['plan'][0]['numero'], 2)
        libro.compensar(**self.compensacion(mov))
        self.assertEqual(libro.estado_libro(self.fotografia)['plan'][0]['numero'], 2)
        self.assertEqual(AplicacionCuotaEducativa.objects.get().pk, app.pk)
        self.assertEqual(libro.resumen_ingresos(Ingreso.objects.all())['sin_destino'], segundo.monto_recibido)
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute('DELETE FROM financiacion_educativa_aplicacioncuotaeducativa WHERE id=%s', [app.pk])

    def test_abono_en_vencimiento_no_posterga_capital_sin_cubrir(self):
        datos = dict(foto=self.fotografia, estado=libro.estado_libro(self.fotografia),
                     fecha=self.cuota.fecha_vencimiento, reglas=libro.reglas_ordinarias())
        insuficiente = self.cuota.interes + 1
        with self.assertRaises(ValidationError) as error:
            libro.calcular_distribucion(**datos, recibido=insuficiente, modo='PRINCIPAL')
        self.assertEqual(error.exception.code, 'DUE_PRINCIPAL_REVIEW_REQUIRED')
        parcial = libro.calcular_distribucion(**datos, recibido=insuficiente, modo='PARTIAL')
        primera = parcial['despues']['plan'][0]
        self.assertEqual(primera['fecha'], self.cuota.fecha_vencimiento.isoformat())
        self.assertEqual(libro.saldo_cuota(primera), self.cuota.capital - 1)
        liquidacion = libro.calcular_distribucion(**datos, recibido=self.fotografia.capital_financiado +
                                                   self.cuota.interes, modo='PAYOFF')
        self.assertEqual(liquidacion['despues']['plan'], [])
        self.assertFalse(Movimiento.objects.exists())
