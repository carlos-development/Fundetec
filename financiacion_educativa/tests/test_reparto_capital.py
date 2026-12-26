from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase, override_settings
from django.urls import reverse

from financiacion_educativa.dashboards.operaciones.reparto_intereses import Distribucion
from financiacion_educativa.models_reparto_intereses import ConvenioRepartoInteresEducativo
from financiacion_educativa.services import libro_pagos
from financiacion_educativa.tests.test_consolidacion_recaudos import DIA1, DIA2, QA, Escenario
from financiacion_educativa.tests.test_libro_pagos import DatosLibro
from financiacion_educativa.tests.test_recaudos_breb import AISLAMIENTO
from financiacion_educativa.tests.test_tablero_recaudos import DatosTableroRecaudos


@override_settings(**AISLAMIENTO)
class CapitalOrdinarioTests(DatosTableroRecaudos, TestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.actor)
        self.crear_convenio(vigente_desde=date(2026, 1, 1), vigente_hasta=date(2026, 12, 31),
                            porcentaje_aprobado=80, recuperar_valor_programa=True)

    def tablero(self, desde, **opciones):
        return self.client.get(self.ruta_tablero(), {
            'desde': desde, 'hasta': '2026-12-01', 'institucion': self.institucion.pk, **opciones})

    def test_plan_tres_cuotas_recuperacion_cruce_y_pagina(self):
        caso, foto, _, _ = self.contrato('QA-JOWALTH-TRES-CUOTAS', plazo_meses=3)
        fechas = [date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)]
        ingresos = [self.movimiento(caso, fecha, aplicar=True) for fecha in fechas]
        primera = Distribucion(377120, 0, Decimal('2285.40'), Decimal('9141.60'))
        cruce = Distribucion(241989, 142711, Decimal('769.40'), Decimal('3077.60'))
        for numero, esperado in ((1, primera), (3, cruce)):
            ruta = reverse('financiacion_educativa_web:operaciones:seguimiento-detalle', args=[caso.pk])
            detalle = self.client.get(ruta, {'cuota': numero})
            self.assertEqual(detalle.status_code, 200)
            self.assertEqual(detalle.context['total_reparto'], esperado)
            self.assertEqual(detalle.context['detalles_reparto'][0][1]['pendiente_programa'],
                             622880 if numero == 1 else 0)
        for _ in range(25):
            self.movimiento(caso, fechas[-1], monto=Decimal(1))
        deuda = self.tablero('2026-12-01', page=2).context
        self.assertEqual(deuda['distribucion_periodo'], cruce)
        self.assertEqual(deuda['pagina'][0].pk, ingresos[-1].pk)
        self.assertEqual(deuda['pagina'][0].distribucion, cruce)
        completa = self.tablero('2026-10-01').context
        total = completa['distribucion_periodo']
        self.assertEqual(total.capital_institucion, foto.valor_financiado)
        self.assertEqual(total.capital_aprobado, Decimal(142711))
        obligacion = self.client.get(ruta).context['reparto_obligacion']
        self.assertEqual(obligacion['distribucion_periodo'], total)
        self.assertEqual(obligacion['pendiente_programas'], 0)
        self.assertEqual(total.total_aprobado + total.total_institucion, completa['totales']['aplicados'])
        self.assertContains(self.tablero('2026-12-01'), 'Ingreso sin aplicar')

    def test_tasas_visibles_solo_si_el_resumen_comparte_porcentaje(self):
        fecha = date(2026, 12, 1)
        self.movimiento(self.solicitud, fecha, aplicar=True)
        self.crear_convenio(institucion=self.otra, porcentaje_aprobado=60,
                            vigente_desde=fecha, vigente_hasta=fecha, recuperar_valor_programa=True)
        otra, _, _, _ = self.contrato('QA-OTRO-CONVENIO', self.otra)
        self.movimiento(otra, fecha, aplicar=True)
        unica = self.tablero(fecha, estado='TO_APPLY')
        for tasa in (20, 80):
            self.assertContains(unica, f'<span class="edu-reparto-tasa">· {tasa} %</span>', html=True)
        mixta = self.tablero(fecha, estado='TO_APPLY', institucion='')
        self.assertContains(mixta, 'Total con reparto')
        self.assertContains(mixta, 'distintos porcentajes de convenio')
        self.assertNotContains(mixta, 'class="edu-reparto-tasa"')

    def test_cuota_posterior_al_tope(self):
        for _ in range(self.fotografia.plazo_meses):
            ingreso = self.movimiento(self.solicitud, date(2026, 11, 1), aplicar=True)
        respuesta = self.tablero('2026-11-01').context
        ultimo = next(i for i in respuesta['pagina'] if i.pk == ingreso.pk)
        self.assertEqual(ultimo.distribucion.capital_institucion, 0)
        self.assertEqual(ultimo.distribucion.capital_aprobado, ingreso.aplicacion.capital_aplicado)
        self.assertEqual(ultimo.pendiente_programa, 0)


@override_settings(**AISLAMIENTO, FINANCIACION_EDUCATIVA_LIBRO_ENABLED=True)
class CapitalParcialTests(DatosLibro, TestCase):
    def test_abono_parcial_compensacion_y_reintentos(self):
        ConvenioRepartoInteresEducativo.objects.create(
            institucion=self.institucion, version='QA-JOWALTH', vigente_desde=self.fecha, vigente_hasta=self.fecha,
            porcentaje_aprobado=80, recuperar_valor_programa=True, aprobado_por=self.aprobador,
            referencia_aprobacion='Ficticio')
        self.client.force_login(self.actor)
        ingreso = self.nuevo_ingreso('80000.03')
        _, token = self.preview(ingreso)
        datos = dict(ingreso_id=ingreso.pk, actor=self.actor, token=token, clave=uuid4(),
                     motivo='Abono sintético', confirmar=True)
        movimiento = libro_pagos.contabilizar(**datos)
        libro_pagos.contabilizar(**datos)
        ruta = reverse('financiacion_educativa_web:operaciones:tablero-recaudos')
        filtros = {'desde': self.fecha, 'hasta': self.fecha}
        def comprobar(capital, interes):
            tablero = self.client.get(ruta, filtros).context
            dist = tablero['distribucion_periodo']
            self.assertEqual(dist.capital_institucion, capital)
            self.assertEqual(dist.capital_aprobado, 0)
            self.assertEqual(dist.interes_aprobado + dist.interes_institucion, interes)
            self.assertEqual(dist.total_institucion + dist.total_aprobado, tablero['totales']['aplicados'])
            detalle = self.client.get(reverse('financiacion_educativa_web:operaciones:seguimiento-detalle',
                                              args=[self.solicitud.pk]), {'cuota': self.cuota.numero})
            self.assertEqual(detalle.context['total_reparto'], dist)
        comprobar(movimiento.capital, movimiento.intereses)
        compensar = self.datos_compensacion(movimiento)
        libro_pagos.compensar(**compensar)
        libro_pagos.compensar(**compensar)
        comprobar(0, 0)


@override_settings(**QA)
class RepartoIndefinidoTests(Escenario, TestCase):
    def test_dos_ingresos_de_una_cuota_y_consulta_posterior(self):
        from unittest.mock import patch

        with patch('django.utils.timezone.localdate', return_value=date(2026, 10, 29)):
            caso, foto, _, _ = self.contrato('QA-REPARTO', plazo_meses=6, valor_plan=Decimal('1200000'))
        segundo, _ = self.registrar(solicitud_id=caso.pk, monto='200000', fecha=DIA2)
        primero, _ = self.registrar(solicitud_id=caso.pk, monto='36607', fecha=DIA1,
                                   clave=uuid4(), referencia='QA-REP-1', evidencia_id=self.evidencia().pk)
        self.abonar(primero)
        self.abonar(segundo)
        self.client.force_login(self.actor)
        tablero = reverse('financiacion_educativa_web:operaciones:tablero-recaudos')
        detalle = reverse('financiacion_educativa_web:operaciones:seguimiento-detalle', args=[caso.pk])
        filtros = {'desde': DIA1, 'hasta': DIA2, 'institucion': self.institucion.pk}
        self.assertIsNone(self.client.get(tablero, filtros).context['distribucion_periodo'])
        ConvenioRepartoInteresEducativo.objects.create(
            institucion=self.institucion, version='QA-ABIERTA', vigente_desde=DIA1, porcentaje_aprobado=80,
            recuperar_valor_programa=True, aprobado_por=self.actor, referencia_aprobacion='Administración directa')
        esperado = Distribucion(222894, 0, Decimal('2742.60'), Decimal('10970.40'))
        self.assertEqual(self.client.get(tablero, filtros).context['distribucion_periodo'], esperado)
        self.assertEqual(self.client.get(detalle, {'cuota': 1}).context['total_reparto'], esperado)
        parcial = self.client.get(tablero, {**filtros, 'desde': DIA2}).context
        self.assertEqual(parcial['distribucion_periodo'], Distribucion(200000, 0))
        self.assertEqual(parcial['recuperado_programas'], 222894)
        self.assertEqual(parcial['pendiente_programas'], foto.valor_financiado - 222894)
