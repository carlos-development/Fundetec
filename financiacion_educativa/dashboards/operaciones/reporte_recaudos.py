"""Read-only bank-date cohort; no projections or allocation of unapplied money."""

from collections import defaultdict
from contextlib import contextmanager
from decimal import Decimal

from django.db import connection, transaction
from django.db.models import Case, F, Q, Sum, Value, When
from django.http import QueryDict
from django.urls import reverse

from financiacion_educativa.models import CuotaAmortizacionEducativa
from financiacion_educativa.models_libro import LineaLibroEducativo
from financiacion_educativa.models_recaudos import ConciliacionRecaudoEducativo
from financiacion_educativa.services.libro_pagos import anotar_cuotas, anotar_ingresos
from .reparto_intereses import (
    CENTAVO, Distribucion, Recuperacion, acumular_reparto, repartir_cuotas, tiene_aplicacion_registrada,
)


SEGMENTOS = (
    ('CONFIRMED', 'Confirmados en banco', Q()),
    ('TO_APPLY', 'Pendientes de aplicar', Q(disponible_libro__gt=0)),
    ('APPLIED', 'Dinero aplicado', Q(aplicado_neto__gt=0)),
)
OPCIONES_SEGMENTO = [(codigo, etiqueta) for codigo, etiqueta, _ in SEGMENTOS]
CERO = Decimal('0.00')


@contextmanager
def instantanea_reparto():
    # El resumen, la página y el desglose deben observar la misma contabilización.
    if connection.vendor != 'postgresql' or connection.in_atomic_block:
        yield
        return
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        yield


def detallar_cuotas_aplicadas(pagina, convenios):
    ingresos = list(pagina)
    cuotas = defaultdict(list)
    signo = Case(When(movimiento__tipo='COMPENSATION', then=Value(-1)), default=Value(1))
    lineas = list(LineaLibroEducativo.objects.filter(
        movimiento__ingreso_id__in=[ingreso.pk for ingreso in ingresos],
        cuota__isnull=False,
    ).values('movimiento__ingreso_id', 'cuota_id', 'cuota__numero').annotate(
        aplicado=Sum(F('importe') * signo),
        capital=Sum(F('importe') * signo, filter=Q(concepto='CAPITAL'), default=CERO),
        interes=Sum(F('importe') * signo, filter=Q(concepto='INTEREST'), default=CERO),
    ).filter(aplicado__gt=0).order_by('cuota__numero', 'cuota_id'))
    # La cobertura de la cuota incluye abonos de otros ingresos y sus compensaciones.
    cubiertas = set(anotar_cuotas(CuotaAmortizacionEducativa.objects.filter(
        pk__in={linea['cuota_id'] for linea in lineas},
    )).filter(cubierta_libro=True).values_list('pk', flat=True))
    for linea in lineas:
        cuotas[linea['movimiento__ingreso_id']].append({
            'numero': linea['cuota__numero'],
            'cubierta': linea['cuota_id'] in cubiertas,
            'interes_neto': linea['interes'].quantize(CENTAVO),
            'capital_neto': linea['capital'].quantize(CENTAVO),
        })
    for ingreso in ingresos:
        if hasattr(ingreso, 'aplicacion'):
            ingreso.cuotas_aplicadas = [{'numero': ingreso.aplicacion.cuota.numero, 'cubierta': True,
                                        'interes_neto': ingreso.aplicacion.interes_aplicado,
                                        'capital_neto': ingreso.aplicacion.capital_aplicado}]
        else:
            ingreso.cuotas_aplicadas = cuotas[ingreso.pk]
        repartir_cuotas(ingreso, convenios)


def cohorte_bancaria(datos):
    consulta = ConciliacionRecaudoEducativo.objects.filter(
        fecha_efectiva__gte=datos['desde'], fecha_efectiva__lte=datos['hasta'],
    )
    if datos.get('institucion'):
        consulta = consulta.filter(reporte__solicitud__institucion_id=datos['institucion'])
    return anotar_ingresos(consulta)


def filtrar_segmento(consulta, segmento):
    predicado = next(predicado for codigo, _, predicado in SEGMENTOS if codigo == segmento)
    return anotar_ingresos(consulta).filter(predicado)


def parametros_cohorte(datos):
    parametros = QueryDict(mutable=True)
    for campo in ('desde', 'hasta', 'institucion', 'estado'):
        if datos.get(campo):
            parametros[campo] = str(datos[campo])
    return parametros


def historial_aplicado(consulta, datos, *, contrato_id=None):
    """Acumula por versión contractual antes de recortar por período o página."""
    if contrato_id is None:
        origen = ConciliacionRecaudoEducativo.objects.filter(
            reporte__fotografia_id__in=consulta.order_by().values('reporte__fotografia_id'),
        )
    else:
        origen = consulta.filter(reporte__fotografia_id=contrato_id)
    if datos.get('hasta'):
        origen = origen.filter(fecha_efectiva__lte=datos['hasta'])
    filas = anotar_ingresos(origen).annotate(registrado=tiene_aplicacion_registrada()).values(
        'pk', 'fecha_efectiva', 'reporte__fotografia_id', 'reporte__fotografia__valor_financiado',
        'reporte__solicitud__institucion_id', 'monto_recibido', 'capital_neto', 'interes_neto', 'registrado',
    ).order_by('reporte__fotografia_id', 'fecha_efectiva', 'confirmada_en', 'pk')
    contrato = None
    for fila in filas.iterator():
        if contrato != fila['reporte__fotografia_id']:
            contrato = fila['reporte__fotografia_id']
            acumulado = CERO
        fila['recuperacion'] = Recuperacion(fila['reporte__fotografia__valor_financiado'], acumulado)
        acumulado += fila['capital_neto'].quantize(CENTAVO)
        if not datos.get('desde') or fila['fecha_efectiva'] >= datos['desde']:
            yield fila


def resumir_meses(consulta, datos, convenios, visibles):
    por_mes = {}
    recuperaciones = {}
    # El flujo llega ordenado por contrato y fecha. Solo hay que retener
    # la última recuperación del contrato en curso, aunque abarque meses.
    programa = contrato_anterior = None
    valor_programas = recuperado = CERO
    for fila in historial_aplicado(consulta, datos, contrato_id=datos.get('contrato_id')):
        fecha = fila['fecha_efectiva']
        institucion_id = fila['reporte__solicitud__institucion_id']
        recibido = fila['monto_recibido']
        recuperacion = fila['recuperacion']
        if visibles is None or fila['pk'] in visibles:
            recuperaciones[fila['pk']] = recuperacion
        inicio = fecha.replace(day=1)
        if inicio not in por_mes:
            por_mes[inicio] = dict(mes=inicio, confirmados=CERO, pendientes=CERO, aplicados=CERO,
                                   capital=CERO, intereses=CERO, cantidad_confirmados=0, cantidad_pendientes=0,
                                   cantidad_aplicados=0, reparto=None, tasas_reparto=set(), interes_sin_convenio=CERO,
                                   distribucion=None, capital_sin_convenio=CERO)
        mes = por_mes[inicio]
        capital = fila['capital_neto'].quantize(CENTAVO)
        interes = fila['interes_neto'].quantize(CENTAVO)
        contrato = fila['reporte__fotografia_id']
        if contrato != contrato_anterior:
            programa = None
            contrato_anterior = contrato
        if programa is not None:
            recuperado += recuperacion.recuperado(capital) - recuperacion.recuperado(CERO)
        aplicado = capital + interes
        pendiente = recibido - aplicado
        mes['confirmados'] += recibido
        mes['capital'] += capital
        mes['intereses'] += interes
        mes['aplicados'] += aplicado
        mes['pendientes'] += pendiente
        mes['cantidad_confirmados'] += 1
        mes['cantidad_aplicados'] += int(aplicado > 0)
        mes['cantidad_pendientes'] += int(pendiente > 0)
        if fila['registrado']:
            convenio = acumular_reparto(mes, convenios, institucion_id, fecha, interes)
            if convenio and convenio.recuperar_valor_programa:
                if programa is None:
                    programa = recuperacion.programa
                    valor_programas += programa
                    recuperado += recuperacion.recuperado(capital)
                if mes['distribucion'] is None:
                    mes['distribucion'] = Distribucion()
                mes['distribucion'].sumar(recuperacion.repartir(capital, interes, convenio))
            else:
                mes['capital_sin_convenio'] += capital
    return [por_mes[inicio] for inicio in sorted(por_mes)], recuperaciones, valor_programas, recuperado


def construir_tablero(consulta, datos, convenios=None, *, visibles=None):
    meses, recuperaciones, valor_programas, recuperado = resumir_meses(consulta, datos, convenios or {}, visibles)
    campos = ('confirmados', 'pendientes', 'aplicados', 'capital', 'intereses')
    totales = {campo: sum((mes[campo] for mes in meses), CERO) for campo in campos}
    for campo in ('confirmados', 'pendientes', 'aplicados'):
        totales['cantidad_' + campo] = sum(mes['cantidad_' + campo] for mes in meses)
    indicadores = []
    ruta = reverse('financiacion_educativa_web:operaciones:tablero-recaudos')
    for (codigo, etiqueta, _), campo in zip(SEGMENTOS, ('confirmados', 'pendientes', 'aplicados')):
        parametros = parametros_cohorte(datos)
        parametros['estado'] = codigo
        indicadores.append({'codigo': codigo, 'etiqueta': etiqueta, 'importe': totales[campo],
            'cantidad': totales['cantidad_' + campo], 'url': ruta + '?' + parametros.urlencode() + '#movimientos',
            'activo': datos['estado'] == codigo})
    repartos = [mes['reparto'] for mes in meses if mes['reparto'] is not None]
    reparto_periodo = None
    if repartos:
        reparto_periodo = {campo: sum((r[campo] for r in repartos), CERO) for campo in ('aprobado', 'institucion')}
    tasas = {tasa for mes in meses for tasa in mes['tasas_reparto']}
    tasa = next(iter(tasas)) if len(tasas) == 1 else None
    distribuciones = [mes['distribucion'] for mes in meses if mes['distribucion'] is not None]
    distribucion = Distribucion() if distribuciones else None
    for incluida in distribuciones:
        distribucion.sumar(incluida)
    return {'distribucion_periodo': distribucion, 'recuperaciones': recuperaciones,
            'valor_programas': valor_programas, 'recuperado_programas': recuperado,
            'pendiente_programas': valor_programas - recuperado,
            'capital_sin_convenio': sum((m['capital_sin_convenio'] for m in meses), CERO),
            'tasa_aprobado': tasa, 'tasa_institucion': 100 - tasa if tasa is not None else None,
            'varias_tasas': len(tasas) > 1, 'meses': meses, 'totales': totales, 'indicadores': indicadores, 'reparto_periodo': reparto_periodo,
            'interes_con_convenio': sum(reparto_periodo.values(), CERO) if reparto_periodo else CERO,
            'interes_sin_convenio': sum((mes['interes_sin_convenio'] for mes in meses), CERO)}
