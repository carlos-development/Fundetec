"""Read-only operational signals; bank movements belong to a contract, not a cuota."""
from decimal import Decimal

from django.db.models import Case, CharField, Count, IntegerField, OuterRef, Subquery, Sum, Value, When, Q
from django.db.models.functions import Coalesce

from financiacion_educativa.models import CuotaAmortizacionEducativa
from financiacion_educativa.models_recaudos import ReporteRecaudoEducativo, ConciliacionRecaudoEducativo
from .libro_pagos import anotar_ingresos, anotar_cuotas


ESTADOS_RECAUDO = (('INCOME', 'Ingreso por aplicar'), ('REPORT', 'Reporte por verificar'),
                  ('NONE', 'Sin recaudo abierto'))


def reportes_abiertos(fotografia):
    disponibles = anotar_ingresos(ConciliacionRecaudoEducativo.objects.filter(
        reporte__fotografia_id=fotografia.pk, reporte__solicitud_id=fotografia.solicitud_id,
    )).filter(disponible_libro__gt=0)
    return ReporteRecaudoEducativo.objects.filter(
        fotografia_id=fotografia.pk, solicitud_id=fotografia.solicitud_id,
        rechazo__isnull=True, vinculo__isnull=True,
    ).filter(Q(conciliacion__isnull=True) | Q(conciliacion__in=disponibles.values('pk')))


def anotar_seguimiento(consulta, *, fotografia_ref, solicitud_ref, hoy):
    movimientos = ReporteRecaudoEducativo.objects.filter(
        fotografia_id=OuterRef(fotografia_ref), solicitud_id=OuterRef(solicitud_ref),
        rechazo__isnull=True, vinculo__isnull=True,
    ).order_by()
    ingresos = anotar_ingresos(ConciliacionRecaudoEducativo.objects.filter(
        reporte__fotografia_id=OuterRef(fotografia_ref), reporte__solicitud_id=OuterRef(solicitud_ref),
        reporte__rechazo__isnull=True)).filter(disponible_libro__gt=0).order_by()
    reportes = movimientos.filter(conciliacion__isnull=True)
    pendientes = anotar_cuotas(CuotaAmortizacionEducativa.objects.filter(
        fotografia_id=OuterRef(fotografia_ref))).filter(cubierta_libro=False).order_by('numero')

    def cantidad(subconsulta):
        return Coalesce(Subquery(subconsulta.values('fotografia_id').annotate(n=Count('pk')).values('n')),
            Value(0), output_field=IntegerField())

    consulta = consulta.annotate(
        ingresos_abiertos=Coalesce(Subquery(ingresos.values('reporte__fotografia_id').annotate(n=Count('pk')).values('n')), Value(0), output_field=IntegerField()),
        reportes_abiertos=cantidad(reportes),
        importe_ingresos=Coalesce(Subquery(ingresos.values('reporte__fotografia_id').annotate(
            total=Sum('disponible_libro')).values('total')), Decimal('0.00')),
        primera_pendiente=Subquery(pendientes.values('numero')[:1]),
        primera_fecha=Subquery(pendientes.values('fecha_vencimiento')[:1]),
        primera_importe=Subquery(pendientes.values('pendiente_neto')[:1]),
        vencidas_obligacion=cantidad(pendientes.filter(fecha_vencimiento__lt=hoy).order_by()),
    )
    return consulta.annotate(
        estado_recaudo=Case(When(ingresos_abiertos__gt=0, then=Value('INCOME')),
            When(reportes_abiertos__gt=0, then=Value('REPORT')), default=Value('NONE'), output_field=CharField()),
        prioridad=Case(When(ingresos_abiertos__gt=0, then=Value(1)),
            When(reportes_abiertos__gt=0, then=Value(2)), default=Value(3), output_field=IntegerField()),
    )


def etiqueta_vencimiento(fecha, hoy):
    return 'Vencida' if fecha < hoy else 'Vence hoy' if fecha == hoy else 'Pr\u00f3ximo vencimiento'
