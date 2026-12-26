from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from io import StringIO
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from allauth.account.models import EmailAddress
from django.core import mail
from django.core.management import call_command, CommandError
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from financiacion_educativa.models import OutboxCorreoEducativo as Correo
from financiacion_educativa.models_libro import MovimientoLibroEducativo
from financiacion_educativa.services import libro_pagos as libro, outbox_correos as cola, recaudos
from financiacion_educativa.services.correos_pagos import construir_correo_pago
from financiacion_educativa.services.notificaciones_pagos import PREFIJO_LIBRO, registrar_aviso_movimiento
from financiacion_educativa.templatetags.recaudo_format import cop_recaudo
from .test_libro_pagos import DatosLibro
from .test_notificaciones_pagos_breb import AISLAR_PAGOS, DatosNotificacionesPagos


CONFIG = dict(AISLAR_PAGOS, FINANCIACION_EDUCATIVA_LIBRO_ENABLED=True,
              BRAND_PUBLIC_BASE_URL='https://portal.example.test')


class DatosAvisos(DatosLibro):
    def setUp(self):
        super().setUp()
        self.solicitud.fecha_nacimiento_estudiante = date(1995, 1, 1)
        self.solicitud.save(update_fields=['fecha_nacimiento_estudiante'])
        self.email = EmailAddress.objects.create(user=self.pagador, email=self.pagador.email, verified=True)

    def aviso(self, m):
        return Correo.objects.get(clave_idempotencia=PREFIJO_LIBRO + str(m.pk))

    def aplicar(self, ingreso, monto):
        _, token = self.preview(ingreso, importe=monto)
        return dict(ingreso_id=ingreso.pk, actor=self.actor, token=token, clave=uuid4(),
                    motivo='Pago sintético', confirmar=True)

    def obsoletos(self):
        for _ in range(2):
            self.assertEqual(cola.procesar_siguiente_correo().estado, 'SUPERSEDED')


@override_settings(**CONFIG)
class AvisosLibroTests(DatosAvisos, TestCase):
    def test_parcial_dos_tramos_replay_y_estado_actual(self):
        ingreso = self.nuevo_ingreso(self.cuota.valor_cuota)
        datos = self.aplicar(ingreso, '10000')
        a = libro.contabilizar(**datos)
        self.assertEqual(libro.contabilizar(**datos), a)
        b = self.registrar(ingreso)
        self.assertEqual(a.capital + a.intereses + b.capital + b.intereses, self.cuota.valor_cuota)
        self.assertNotEqual(self.aviso(a).message_id, self.aviso(b).message_id)
        self.assertEqual(Correo.objects.count(), 4)
        self.assertFalse(mail.outbox)
        self.obsoletos()
        for m, titulo in [(a, 'Abono parcial'), (b, 'Cuota cubierta')]:
            self.assertEqual(cola.procesar_siguiente_correo().estado, 'SENT')
            msg = mail.outbox[-1]
            self.assertIn(titulo, msg.subject)
            self.assertIn('Próxima cuota pendiente · 2', msg.body)
            self.assertIn('Disponible sin aplicar de este ingreso: $0,00', msg.body)
            for texto in [msg.body, msg.alternatives[0].content]:
                self.assertIn(cop_recaudo(m.capital + m.intereses), texto)
                self.assertIn(reverse('financiacion_educativa_web:pagos', args=[self.solicitud.pk]), texto)
                self.assertNotIn(ingreso.referencia_verificada, texto)
                self.assertNotIn('reparto', texto.lower())
        self.assertFalse(cola.procesar_siguiente_correo().procesado)

    def test_dos_ingresos_un_solo_cierre(self):
        a = self.registrar(self.nuevo_ingreso('10000'))
        b = self.registrar(self.nuevo_ingreso(self.cuota.valor_cuota - Decimal('10000')))
        self.assertIn('Abono parcial', construir_correo_pago(outbox=self.aviso(a)).subject)
        cierre = construir_correo_pago(outbox=self.aviso(b))
        self.assertIn('Cuota cubierta', cierre.subject)
        self.assertIn('Importe aplicado: ' + cop_recaudo(b.capital + b.intereses), cierre.body)
        self.assertEqual(a.intereses + b.intereses, self.cuota.interes)
        self.assertEqual(a.capital + b.capital, self.cuota.capital)

    def test_varias_cuotas(self):
        m = self.registrar(self.nuevo_ingreso(self.cuota.valor_cuota + Decimal('100'), date(2026, 10, 5)))
        msg = construir_correo_pago(outbox=self.aviso(m))
        self.assertIn('varias cuotas', msg.subject)
        self.assertIn('Cuota 1', msg.body)
        self.assertIn('Cubierta', msg.body)
        self.assertIn('Cuota 2', msg.body)
        self.assertIn('Abono parcial', msg.body)

    def test_abono_capital(self):
        m = self.registrar(self.nuevo_ingreso('400000'), 'PRINCIPAL')
        msg = construir_correo_pago(outbox=self.aviso(m))
        self.assertIn('extraordinario', msg.subject)
        self.assertIn(cop_recaudo(m.capital), msg.body)

    def test_liquidacion_separa_excedente(self):
        m = self.registrar(self.nuevo_ingreso('2000000'), 'PAYOFF')
        msg = construir_correo_pago(outbox=self.aviso(m))
        self.assertGreater(m.sin_destino, 0)
        self.assertIn('Liquidación completa', msg.subject)
        self.assertIn('Importe aplicado: ' + cop_recaudo(m.importe - m.sin_destino), msg.body)
        self.assertIn('Disponible sin aplicar de este ingreso: ' + cop_recaudo(m.sin_destino), msg.body)
        self.assertIn('Cuotas pendientes: Ninguna', msg.body)
        self.assertEqual(msg.body.count('Cubierta'), len(m.estado_antes['plan']))

    def test_compensacion_sustituye_original_no_enviado(self):
        m = self.registrar(self.nuevo_ingreso())
        datos = self.datos_compensacion(m)
        ajuste = libro.compensar(**datos)
        self.assertEqual(libro.compensar(**datos), ajuste)
        self.obsoletos()
        self.assertEqual(cola.procesar_siguiente_correo().estado, 'SUPERSEDED')
        self.assertEqual(cola.procesar_siguiente_correo().estado, 'SENT')
        self.assertIn('Importe revertido', mail.outbox[0].body)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.aviso(ajuste).intentos, 1)

    def test_compensacion_conserva_enviado(self):
        m = self.registrar(self.nuevo_ingreso())
        self.obsoletos()
        self.assertEqual(cola.procesar_siguiente_correo().estado, 'SENT')
        libro.compensar(**self.datos_compensacion(m))
        self.assertEqual(cola.procesar_siguiente_correo().estado, 'SENT')
        self.assertEqual(self.aviso(m).estado, 'SENT')
        self.assertEqual(len(mail.outbox), 2)

    def test_manual_y_asociacion_tardia(self):
        ingreso, _ = recaudos.registrar_pago_recibido(solicitud_id=self.solicitud.pk, actor=self.actor,
            cuenta_id=self.receptor.cuenta_id, monto='50000', fecha=self.fecha,
            referencia=uuid4().hex, evidencia_id=self.evidencia().pk, clave=uuid4())
        m = self.registrar(ingreso)
        r, _ = self.reportar(monto=ingreso.monto_recibido, fecha=self.fecha)
        self.escanear(r.comprobante_id)
        recaudos.vincular_reporte(reporte_id=r.pk, ingreso_id=ingreso.pk, actor=self.actor, motivo='Datos QA')
        self.assertEqual(self.aviso(m).reporte_recaudo_id, ingreso.reporte_id)
        self.assertEqual([cola.procesar_siguiente_correo().estado for _ in range(3)],
                         ['SUPERSEDED', 'SENT', 'SUPERSEDED'])
        self.assertEqual(len(mail.outbox), 1)

    def test_verificacion_posterior_y_no_reactivar_banco(self):
        self.email.delete()
        m = self.registrar(self.nuevo_ingreso())
        self.assertEqual(self.aviso(m).estado, 'FAILED')
        self.assertTrue(MovimientoLibroEducativo.objects.filter(pk=m.pk).exists())
        banco = Correo.objects.get(codigo_mensaje='BREB_INCOME_CONFIRMED')
        EmailAddress.objects.create(user=self.pagador, email=self.pagador.email, verified=True)
        self.assertEqual(cola.reintentar_fallidos(outbox_id=banco.pk), 0)
        self.assertEqual(cola.reintentar_fallidos(outbox_id=self.aviso(m).pk), 1)
        self.assertEqual(cola.procesar_siguiente_correo().estado, 'SENT')

    def test_menor_solo_tutor(self):
        tutor, _ = DatosNotificacionesPagos.menor(self)
        m = self.registrar(self.nuevo_ingreso())
        self.assertEqual(self.aviso(m).destinatarios, [tutor.email])

    def test_cambio_destino(self):
        m = self.registrar(self.nuevo_ingreso())
        self.obsoletos()
        self.pagador.email = 'nuevo@example.test'
        self.pagador.save(update_fields=['email'])
        self.assertEqual(cola.procesar_siguiente_correo().estado, 'FAILED')
        self.assertEqual(self.aviso(m).codigo_ultimo_error, 'PAYMENT_RECIPIENT_UNVERIFIED')
        self.assertFalse(mail.outbox)

    def test_error_smtp_ambiguo_y_resolucion(self):
        m = self.registrar(self.nuevo_ingreso())
        self.obsoletos()
        with patch('django.core.mail.message.EmailMultiAlternatives.send', side_effect=ConnectionRefusedError):
            self.assertEqual(cola.procesar_siguiente_correo().estado, 'RETRYING')
        aviso = self.aviso(m)
        Correo.objects.filter(pk=aviso.pk).update(proxima_ejecucion_en=timezone.now())
        with patch('django.core.mail.message.EmailMultiAlternatives.send', side_effect=TimeoutError):
            self.assertEqual(cola.procesar_siguiente_correo().estado, 'AMBIGUOUS')
        self.assertFalse(cola.procesar_siguiente_correo().procesado)
        cola.resolver_ambiguos(outbox_id=aviso.pk, resolucion='SENT')
        self.assertEqual(self.aviso(m).message_id, aviso.message_id)
        self.assertEqual(self.aviso(m).estado, 'SENT')
        self.assertEqual(MovimientoLibroEducativo.objects.count(), 1)

    @override_settings(FINANCIACION_EDUCATIVA_BREB_PAYMENT_EMAILS_ENABLED=False)
    def test_pausa_y_rollback(self):
        ingreso = self.nuevo_ingreso()
        with transaction.atomic():
            self.registrar(ingreso)
            self.assertEqual(Correo.objects.count(), 3)
            transaction.set_rollback(True)
        self.assertFalse(MovimientoLibroEducativo.objects.exists())
        self.assertEqual(Correo.objects.count(), 2)
        m = self.registrar(ingreso)
        self.assertFalse(cola.procesar_siguiente_correo().procesado)
        self.assertEqual(self.aviso(m).intentos, 0)

    def test_recuperacion_selectiva(self):
        with patch.object(libro, 'registrar_aviso_movimiento'):
            m = self.registrar(self.nuevo_ingreso())

        def recuperar(*args):
            call_command('recuperar_aviso_libro', '--movimiento', str(m.pk), *args, stdout=StringIO())

        self.email.delete()
        with self.assertRaises(CommandError):
            recuperar('--encolar')
        EmailAddress.objects.create(user=self.pagador, email=self.pagador.email, verified=True)
        recuperar()
        self.assertEqual(Correo.objects.count(), 2)
        recuperar('--encolar')
        recuperar('--encolar')
        self.assertFalse(registrar_aviso_movimiento(m)[1])
        self.assertEqual(Correo.objects.count(), 3)
        self.assertFalse(mail.outbox)


@override_settings(**CONFIG)
class CarreraAvisosTests(DatosAvisos, TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_compensacion_espera_despacho_y_preserva_original(self):
        m = self.registrar(self.nuevo_ingreso())
        self.obsoletos()
        datos = self.datos_compensacion(m)
        entro, liberar = Event(), Event()

        def smtp(*args, **kwargs):
            entro.set()
            if not liberar.wait(15):
                raise TimeoutError
            return 1

        esperando = Event()
        pids = []

        def compensar():
            connection.ensure_connection()
            pids.append(connection.connection.get_backend_pid())
            esperando.set()
            return libro.compensar(**datos)

        def ejecutar(funcion):
            try:
                return funcion()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool, patch(
                'django.core.mail.message.EmailMultiAlternatives.send', side_effect=smtp):
            entrega = pool.submit(ejecutar, cola.procesar_siguiente_correo)
            self.assertTrue(entro.wait(10))
            try:
                ajuste = pool.submit(ejecutar, compensar)
                self.assertTrue(esperando.wait(5))
                limite = monotonic() + 5
                with connection.cursor() as cursor:
                    while monotonic() < limite:
                        cursor.execute('SELECT cardinality(pg_blocking_pids(%s))', [pids[0]])
                        if cursor.fetchone()[0]:
                            break
                        sleep(.02)
                    else:
                        self.fail('La compensación no esperó la entrega en curso.')
                self.assertFalse(ajuste.done())
            finally:
                liberar.set()
            self.assertEqual(entrega.result(timeout=20).estado, 'SENT')
            c = ajuste.result(timeout=20)
        self.assertEqual(self.aviso(m).estado, 'SENT')
        self.assertEqual(self.aviso(c).estado, 'PENDING')
