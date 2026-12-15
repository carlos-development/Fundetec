"""Indicadores y claves de página de Cartera en una sola instantánea PostgreSQL."""
from decimal import Decimal

from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Count, Sum

from financiacion_educativa.models_recaudos import ReporteRecaudoEducativo, ConciliacionRecaudoEducativo
from financiacion_educativa.services.libro_pagos import anotar_ingresos


def resumen_pagina(base, datos, hoy):
    # Compilar los filtros de usuario con Django, sin interpolarlos. La subconsulta
    # incluye autorización, versión, exclusión de proyecciones y rango contractual.
    cuotas, args = base.order_by().values(
        'id', 'fotografia_id', 'numero', 'fecha_vencimiento', 'valor_cuota', 'capital', 'interes',
    ).query.sql_with_params()
    ingresos, args_i = anotar_ingresos(ConciliacionRecaudoEducativo.objects.all()).filter(
        disponible_libro__gt=0, reporte__rechazo__isnull=True,
    ).order_by().values('reporte__fotografia_id').annotate(
        cantidad=Count('pk'), importe=Sum('disponible_libro')).query.sql_with_params()
    reportes, args_r = ReporteRecaudoEducativo.objects.filter(
        rechazo__isnull=True, vinculo__isnull=True, conciliacion__isnull=True,
    ).order_by().values('fotografia_id').annotate(cantidad=Count('pk')).query.sql_with_params()
    por_obligacion = datos['vista'] == 'obligaciones'
    # Solo se devuelven identificadores para la selección actual. Se hidratan
    # con el selector habitual, que también se usa en el detalle.
    sql = f"""
    WITH calendario(id,foto,numero,vence,valor,capital,interes) AS ({cuotas}),
    ingresos(foto,cantidad,importe) AS MATERIALIZED ({ingresos}),
    reportes(foto,cantidad) AS MATERIALIZED ({reportes}),
    aplicaciones AS (
        SELECT l.cuota_id,
            SUM(l.importe * CASE WHEN m.tipo='COMPENSATION' THEN -1 ELSE 1 END)
                FILTER (WHERE l.concepto='CAPITAL') AS cap,
            SUM(l.importe * CASE WHEN m.tipo='COMPENSATION' THEN -1 ELSE 1 END)
                FILTER (WHERE l.concepto='INTEREST') AS interes
        FROM financiacion_educativa_linealibroeducativo l
        JOIN financiacion_educativa_movimientolibroeducativo m ON m.id=l.movimiento_id
        WHERE l.cuota_id IS NOT NULL GROUP BY l.cuota_id
    ), neto AS (
        SELECT c.*, COALESCE(a.capital_aplicado,0)+COALESCE(l.cap,0) AS pagoc,
               COALESCE(a.interes_aplicado,0)+COALESCE(l.interes,0) AS pagoi,
               CASE WHEN i.foto IS NOT NULL THEN 1 WHEN r.foto IS NOT NULL THEN 2 ELSE 3 END AS prioridad
        FROM calendario c
        LEFT JOIN financiacion_educativa_aplicacioncuotaeducativa a ON a.cuota_id=c.id
        LEFT JOIN aplicaciones l ON l.cuota_id=c.id
        LEFT JOIN ingresos i ON i.foto=c.foto LEFT JOIN reportes r ON r.foto=c.foto
    ), seleccion AS MATERIALIZED (
        SELECT n.*, b.codigo
        FROM neto n
        CROSS JOIN LATERAL (VALUES
            ('aplicados',pagoc>0 OR pagoi>0),
            ('vencidas',vence<%s), ('primeras',numero=1 AND vence<%s),
            ('hoy',vence=%s), ('proximas',vence>%s AND vence<=%s+30)
        ) b(codigo,incluir)
        WHERE b.incluir AND (b.codigo='aplicados' OR pagoc<capital OR pagoi<interes)
    ), grupo AS (
        SELECT foto, MIN(vence) AS vence, MIN(prioridad) AS prioridad
        FROM seleccion WHERE codigo=%s GROUP BY foto
    ), senales AS (
        SELECT COALESCE(SUM(i.cantidad),0), COALESCE(SUM(r.cantidad),0), COALESCE(SUM(i.importe),0),
               ARRAY_AGG(g.foto ORDER BY g.vence,g.prioridad,g.foto) FILTER (WHERE %s)
        FROM grupo g LEFT JOIN ingresos i USING(foto) LEFT JOIN reportes r USING(foto)
    )
    SELECT z.*,s.* FROM (SELECT codigo, COUNT(*), COUNT(DISTINCT foto), SUM(valor-pagoc-pagoi), SUM(pagoc), SUM(pagoi),
           ARRAY_AGG(id ORDER BY vence,prioridad,foto,numero) FILTER (WHERE codigo=%s AND NOT %s)
    FROM seleccion GROUP BY codigo) z CROSS JOIN senales s
    """
    with connection.cursor() as cur:
        cur.execute(sql, (*args, *args_i, *args_r, hoy, hoy, hoy, hoy, hoy, datos['bandeja'], por_obligacion,
                          datos['bandeja'], por_obligacion))
        resumenes = {}
        claves = []
        senales = dict(ingresos=0, reportes=0, importe=Decimal(0))
        for codigo, cantidad, obligaciones, pendiente, capital, intereses, ids, num_i, num_r, importe, fotos in cur.fetchall():
            aplicado = codigo == 'aplicados'
            cifras = dict(cuotas=cantidad, obligaciones=obligaciones, importe=capital+intereses if aplicado else pendiente)
            if aplicado:
                cifras.update(capital=capital, intereses=intereses)
            resumenes[codigo] = cifras
            if codigo == datos['bandeja']:
                claves = fotos if por_obligacion else ids
                senales = dict(ingresos=int(num_i), reportes=int(num_r), importe=importe)
    return resumenes, senales, Paginator(claves, 25).get_page(datos['page'])
