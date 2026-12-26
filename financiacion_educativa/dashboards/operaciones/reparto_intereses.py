from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Exists, OuterRef, Q

from financiacion_educativa.models_reparto_intereses import ConvenioRepartoInteresEducativo
from financiacion_educativa.models_libro import MovimientoLibroEducativo


CERO = Decimal('0.00')
CENTAVO = Decimal('0.01')


def cargar_convenios(datos):
    consulta = ConvenioRepartoInteresEducativo.objects.all()
    if datos.get('hasta'):
        consulta = consulta.filter(vigente_desde__lte=datos['hasta'])
    if datos.get('desde'):
        consulta = consulta.filter(Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=datos['desde']))
    if datos.get('institucion'):
        consulta = consulta.filter(institucion_id=datos['institucion'])
    por_institucion = defaultdict(list)
    for convenio in consulta:
        por_institucion[convenio.institucion_id].append(convenio)
    return por_institucion


def _convenio_aplicable(convenios, institucion_id, fecha):
    vigentes = [convenio for convenio in convenios.get(institucion_id, ())
                if convenio.vigente_desde <= fecha and (convenio.vigente_hasta is None or fecha <= convenio.vigente_hasta)]
    return vigentes[0] if len(vigentes) == 1 else None


def _parte_aprobado(importe, convenio):
    return (importe * convenio.porcentaje_aprobado / 100).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def _partes(importe, aprobado):
    return {'aprobado': aprobado, 'institucion': importe - aprobado}


@dataclass
class Distribucion:
    capital_institucion: Decimal = CERO
    capital_aprobado: Decimal = CERO
    interes_institucion: Decimal = CERO
    interes_aprobado: Decimal = CERO

    @property
    def total_institucion(self):
        return self.capital_institucion + self.interes_institucion

    @property
    def total_aprobado(self):
        return self.capital_aprobado + self.interes_aprobado

    @property
    def total(self):
        return self.total_institucion + self.total_aprobado

    def sumar(self, otra):
        self.capital_institucion += otra.capital_institucion
        self.capital_aprobado += otra.capital_aprobado
        self.interes_institucion += otra.interes_institucion
        self.interes_aprobado += otra.interes_aprobado


@dataclass(frozen=True)
class Recuperacion:
    programa: Decimal
    anterior: Decimal

    def recuperado(self, capital):
        return min(self.programa, self.anterior + capital)

    def repartir(self, capital, interes, convenio, interes_previo=CERO):
        institucion = self.recuperado(capital) - self.recuperado(CERO)
        aprobado = _parte_aprobado(interes_previo + interes, convenio) - _parte_aprobado(interes_previo, convenio)
        return Distribucion(institucion, capital - institucion, interes - aprobado, aprobado)


def tiene_aplicacion_registrada():
    return Q(aplicacion__isnull=False) | Exists(MovimientoLibroEducativo.objects.filter(
        ingreso_id=OuterRef('pk'),
    ).filter(Q(capital__gt=0) | Q(intereses__gt=0)))


def repartir_cuotas(ingreso, convenios):
    convenio = _convenio_aplicable(convenios, ingreso.reporte.solicitud.institucion_id, ingreso.fecha_efectiva)
    ingreso.convenio_reparto = convenio
    cuotas = ingreso.cuotas_aplicadas
    neto = ingreso.interes_neto.quantize(CENTAVO)
    ingreso.mostrar_reparto_sin_cuota = not cuotas and bool(neto)
    ingreso.reparto_sin_cuota = None
    if convenio is None:
        return

    # Round once per bank movement; cumulative rounding distributes that cent total across its rows.
    acumulado = aprobado_anterior = capital_cuotas = CERO
    for cuota in cuotas:
        interes = cuota['interes_neto']
        if convenio.recuperar_valor_programa:
            capital = cuota['capital_neto']
            inicio = Recuperacion(ingreso.recuperacion.programa, ingreso.recuperacion.anterior + capital_cuotas)
            cuota['distribucion'] = inicio.repartir(capital, interes, convenio, acumulado)
            cuota['recuperado'] = inicio.recuperado(capital)
            cuota['pendiente_programa'] = inicio.programa - cuota['recuperado']
            capital_cuotas += capital
        acumulado += interes
        aprobado = _parte_aprobado(acumulado, convenio)
        cuota['reparto'] = _partes(interes, aprobado - aprobado_anterior)
        aprobado_anterior = aprobado

    diferencia = neto - acumulado
    if convenio.recuperar_valor_programa and ingreso.tiene_aplicacion_registrada:
        ingreso.distribucion = ingreso.recuperacion.repartir(ingreso.capital_neto, neto, convenio)
        ingreso.recuperado = ingreso.recuperacion.recuperado(ingreso.capital_neto)
        ingreso.pendiente_programa = ingreso.recuperacion.programa - ingreso.recuperado
        if ingreso.capital_neto != capital_cuotas or diferencia or not cuotas:
            inicio = Recuperacion(ingreso.recuperacion.programa, ingreso.recuperacion.anterior + capital_cuotas)
            ingreso.distribucion_sin_cuota = inicio.repartir(ingreso.capital_neto - capital_cuotas, diferencia, convenio, acumulado)
    if diferencia or (not cuotas and ingreso.tiene_aplicacion_registrada):
        ingreso.mostrar_reparto_sin_cuota = True
        ingreso.reparto_sin_cuota = _partes(diferencia, _parte_aprobado(neto, convenio) - aprobado_anterior)


def acumular_reparto(mes, convenios, institucion_id, fecha, interes):
    convenio = _convenio_aplicable(convenios, institucion_id, fecha)
    if convenio is None:
        mes['interes_sin_convenio'] += interes
        return
    mes['tasas_reparto'].add(convenio.porcentaje_aprobado)
    if mes['reparto'] is None:
        mes['reparto'] = _partes(CERO, CERO)
    aprobado = _parte_aprobado(interes, convenio)
    mes['reparto']['aprobado'] += aprobado
    mes['reparto']['institucion'] += interes - aprobado
    return convenio
