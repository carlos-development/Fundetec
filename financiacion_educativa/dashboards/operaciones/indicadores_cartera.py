"""Indicadores y claves de página de Cartera en una sola instantánea PostgreSQL."""
from datetime import timedelta
from decimal import Decimal

from django.core.paginator import Paginator
from django.db import connection
from django.db.models import BooleanField, Count, Func, Q, Sum, Value

from financiacion_educativa.models_libro import LineaLibroEducativo
from financiacion_educativa.models_recaudos import ReporteRecaudoEducativo, ConciliacionRecaudoEducativo
from financiacion_educativa.services.libro_pagos import anotar_ingresos


class _TieneVencimiento(Func):
    output_field = BooleanField()

    def as_postgresql(self, compiler, connection, **extra_context):
        partes = [compiler.compile(expr) for expr in self.source_expressions]
        (plan, p1), (desde, p2), (hasta, p3) = partes
        sql = (f"EXISTS (SELECT 1 FROM jsonb_array_elements(({plan})->'plan') AS cuota "
               f"WHERE cuota->>'fecha' BETWEEN {desde} AND {hasta})")
        return sql, (*p1, *p2, *p3)


def filtrar_vencimientos(consulta, desde, hasta):
    return consulta.filter(_TieneVencimiento('estado_actual_libro', Value(desde), Value(hasta)))


def resumen_pagina(base, datos, hoy):
    # Compilar los filtros de usuario con Django, sin interpolarlos. La subconsulta
    # incluye autorización, versión, exclusión de proyecciones y rango contractual.
    # Más allá de 30 días solo importan cuotas que puedan tener un pago.
    # Una línea compensada se descarta al calcular el neto, nunca por fecha.
    candidatas = base.filter(
        Q(fecha_vencimiento__lte=hoy + timedelta(days=30)) | Q(aplicacion_recaudo__isnull=False) |
        Q(pk__in=LineaLibroEducativo.objects.filter(cuota__isnull=False).order_by().values('cuota_id')))
    cuotas, args = candidatas.order_by().values(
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
    # El mismo orden de la hidratación. SQL descarta las claves fuera de
    # la página antes de transmitirlas. Paginator mantiene su semántica
    # para texto inválido (primera) y números fuera de rango (última).
    try:
        pagina = int(datos['page'])
    except (TypeError, ValueError):
        pagina = 1
    limite = 25
    origen = ('SELECT foto AS clave, vence, prioridad, foto, 0 AS numero FROM grupo' if por_obligacion else
              'SELECT id AS clave, vence, prioridad, foto, numero FROM elegidas')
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
    ), elegidas AS MATERIALIZED (
        SELECT * FROM seleccion WHERE codigo=%s
    ), grupo AS (
        SELECT foto, MIN(vence) AS vence, MIN(prioridad) AS prioridad
        FROM elegidas GROUP BY foto
    ), senales AS (
        SELECT COALESCE(SUM(i.cantidad),0), COALESCE(SUM(r.cantidad),0), COALESCE(SUM(i.importe),0)
        FROM grupo g LEFT JOIN ingresos i USING(foto) LEFT JOIN reportes r USING(foto)
    ), claves AS MATERIALIZED ({origen}),
    ventana AS (
        SELECT ARRAY(SELECT clave FROM claves ORDER BY vence,prioridad,foto,numero
            LIMIT %s OFFSET (SELECT LEAST(%s, GREATEST(count(*)-1,0)/%s)*%s FROM claves)) AS ids
    )
    SELECT z.*,v.ids,s.* FROM (SELECT codigo, COUNT(*), COUNT(DISTINCT foto),
           SUM(valor-pagoc-pagoi), SUM(pagoc), SUM(pagoi)
    FROM seleccion GROUP BY codigo) z CROSS JOIN senales s CROSS JOIN ventana v
    """
    with connection.cursor() as cur:
        indice = min(pagina - 1, 2**31) if pagina > 0 else 2**31
        cur.execute(sql, (*args, *args_i, *args_r, hoy, hoy, hoy, hoy, hoy, datos['bandeja'],
                          limite, indice, limite, limite))
        resumenes = {}
        total = 0
        claves = []
        senales = dict(ingresos=0, reportes=0, importe=Decimal(0))
        for codigo, cantidad, obligaciones, pendiente, capital, intereses, ids, num_i, num_r, importe in cur.fetchall():
            aplicado = codigo == 'aplicados'
            cifras = dict(cuotas=cantidad, obligaciones=obligaciones, importe=capital+intereses if aplicado else pendiente)
            if aplicado:
                cifras.update(capital=capital, intereses=intereses)
            resumenes[codigo] = cifras
            if codigo == datos['bandeja']:
                claves = ids
                total = obligaciones if por_obligacion else cantidad
                senales = dict(ingresos=int(num_i), reportes=int(num_r), importe=importe)
    resultado = Paginator(range(total), limite).get_page(pagina)
    resultado.object_list = claves
    return resumenes, senales, resultado
