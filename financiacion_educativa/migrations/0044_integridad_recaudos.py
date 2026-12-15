"""Protect immutable receipts and allocations even outside model.save() on PostgreSQL."""
from django.db import migrations


INMUTABLES = (
    'reporterecaudoeducativo', 'conciliacionrecaudoeducativo', 'rechazoreporterecaudoeducativo',
    'vinculoreporteingreso', 'aplicacioncuotaeducativa', 'movimientolibroeducativo',
    'linealibroeducativo', 'politicalibroeducativo', 'archivorecaudoeducativo',
)

SQL = """
-- Refuse to install over inconsistent history. Never "repair" historical amounts.
DO $$
BEGIN
    IF EXISTS (
        SELECT FROM financiacion_educativa_conciliacionrecaudoeducativo i
          LEFT JOIN financiacion_educativa_aplicacioncuotaeducativa a ON a.conciliacion_id=i.id
          LEFT JOIN financiacion_educativa_movimientolibroeducativo m ON m.ingreso_id=i.id
         GROUP BY i.id,a.id
        HAVING (a.id IS NOT NULL AND COUNT(m.id)>0)
            OR (a.id IS NOT NULL AND a.capital_aplicado+a.interes_aplicado<>i.monto_recibido)
            OR SUM((m.capital+m.intereses)*CASE WHEN m.tipo='COMPENSATION' THEN -1 ELSE 1 END)
               NOT BETWEEN 0 AND i.monto_recibido
    ) THEN
        RAISE EXCEPTION 'Hay ingresos históricos incompatibles. Detenga y concilie antes de migrar.';
    END IF;
END $$;

CREATE FUNCTION edu_proteger_historial() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Historial de recaudos inmutable' USING ERRCODE='23514';
END $$;

CREATE FUNCTION edu_resolver_reporte() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    r financiacion_educativa_reporterecaudoeducativo%ROWTYPE;
BEGIN
    SELECT * INTO STRICT r FROM financiacion_educativa_reporterecaudoeducativo
        WHERE id=NEW.reporte_id FOR UPDATE;
    IF EXISTS (SELECT FROM financiacion_educativa_vinculoreporteingreso WHERE reporte_id=r.id)
        OR EXISTS (SELECT FROM financiacion_educativa_rechazoreporterecaudoeducativo WHERE reporte_id=r.id)
        OR EXISTS (SELECT FROM financiacion_educativa_conciliacionrecaudoeducativo WHERE reporte_id=r.id) THEN
        RAISE EXCEPTION 'El reporte ya fue resuelto' USING ERRCODE='23514';
    END IF;
    IF TG_ARGV[0]='vinculo' THEN
        IF r.origen <> 'PAYER' OR NOT EXISTS (
            SELECT FROM financiacion_educativa_conciliacionrecaudoeducativo i
              JOIN financiacion_educativa_reporterecaudoeducativo o ON o.id=i.reporte_id
              JOIN financiacion_educativa_receptorbrebeducativo b ON b.id=r.receptor_id
             WHERE i.id=NEW.ingreso_id AND b.cuenta_id=i.cuenta_id
               AND o.fotografia_id=r.fotografia_id AND o.solicitud_id=r.solicitud_id
        ) THEN
            RAISE EXCEPTION 'Vínculo incompatible' USING ERRCODE='23514';
        END IF;
    ELSIF TG_ARGV[0]='ingreso' THEN
        IF NEW.referencia_verificada !~ '^[A-Z0-9][A-Z0-9._/-]{0,119}$' THEN
            RAISE EXCEPTION 'Referencia bancaria sin normalizar' USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION edu_cotejar_aplicacion() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    ingreso uuid;
    foto uuid;
    fecha date;
    anterior integer;
BEGIN
    IF TG_ARGV[0]='libro' THEN
        ingreso := NEW.ingreso_id;
    ELSE
        ingreso := NEW.conciliacion_id;
    END IF;
    SELECT r.fotografia_id, i.fecha_efectiva INTO STRICT foto, fecha
      FROM financiacion_educativa_conciliacionrecaudoeducativo i
      JOIN financiacion_educativa_reporterecaudoeducativo r ON r.id=i.reporte_id
     WHERE i.id=ingreso FOR UPDATE OF i;
    PERFORM 1 FROM financiacion_educativa_condicionesfinancieras WHERE id=foto FOR UPDATE;
    SELECT COALESCE(MAX(secuencia),0) INTO anterior
      FROM financiacion_educativa_movimientolibroeducativo WHERE fotografia_id=foto;
    IF TG_ARGV[0]='libro' THEN
        IF NEW.fotografia_id<>foto OR NEW.fecha_bancaria<>fecha OR NEW.secuencia<>anterior+1
           OR NEW.capital+NEW.intereses<=0 THEN
            RAISE EXCEPTION 'Versión, secuencia, importe o fecha incompatibles' USING ERRCODE='23514';
        END IF;
    ELSIF anterior>0 OR NEW.fecha_efectiva<>fecha OR NOT EXISTS (
        SELECT FROM financiacion_educativa_cuotaamortizacioneducativa
         WHERE id=NEW.cuota_id AND fotografia_id=foto
           AND capital=NEW.capital_aplicado AND interes=NEW.interes_aplicado
    ) THEN
        RAISE EXCEPTION 'Aplicación histórica incompatible con el contrato o libro' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION edu_cuadrar_lineas() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    movimiento uuid;
BEGIN
    IF TG_ARGV[0]='libro' THEN
        movimiento := NEW.id;
    ELSE
        movimiento := NEW.movimiento_id;
    END IF;
    IF EXISTS (
        SELECT FROM financiacion_educativa_movimientolibroeducativo m
          LEFT JOIN financiacion_educativa_linealibroeducativo l ON l.movimiento_id=m.id
          LEFT JOIN financiacion_educativa_cuotaamortizacioneducativa c ON c.id=l.cuota_id
         WHERE m.id=movimiento GROUP BY m.id
        HAVING COALESCE(SUM(l.importe) FILTER (WHERE l.concepto='CAPITAL'),0)<>m.capital
            OR COALESCE(SUM(l.importe) FILTER (WHERE l.concepto='INTEREST'),0)<>m.intereses
            OR COALESCE(SUM(l.importe) FILTER (WHERE l.concepto='UNALLOCATED'),0)<>m.sin_destino
            OR COALESCE(SUM(l.importe),0)<>m.importe
            OR BOOL_OR(c.fotografia_id<>m.fotografia_id)
    ) THEN
        RAISE EXCEPTION 'Líneas incompatibles con el asiento' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END $$;
"""

TRIGGERS = (
    ('vinculoreporteingreso', 'resolver_reporte', 'vinculo'),
    ('conciliacionrecaudoeducativo', 'resolver_reporte', 'ingreso'),
    ('rechazoreporterecaudoeducativo', 'resolver_reporte', 'rechazo'),
    ('movimientolibroeducativo', 'cotejar_aplicacion', 'libro'),
    ('aplicacioncuotaeducativa', 'cotejar_aplicacion', 'integra'),
    ('movimientolibroeducativo', 'cuadrar_lineas', 'libro'),
    ('linealibroeducativo', 'cuadrar_lineas', 'linea'),
)


def instalar(apps, editor):
    if editor.connection.vendor != 'postgresql':
        return
    editor.execute(SQL, params=None)
    for tabla in INMUTABLES:
        editor.execute(f'CREATE TRIGGER proteger_historial BEFORE UPDATE OR DELETE ON financiacion_educativa_{tabla} '
                       'FOR EACH ROW EXECUTE FUNCTION edu_proteger_historial()')
    for tabla, funcion, tipo in TRIGGERS:
        diferido = funcion == 'cuadrar_lineas'
        clase = 'CONSTRAINT ' if diferido else ''
        tiempo = 'AFTER' if diferido else 'BEFORE'
        plazo = 'DEFERRABLE INITIALLY DEFERRED' if diferido else ''
        editor.execute(f'CREATE {clase}TRIGGER {funcion} {tiempo} INSERT ON financiacion_educativa_{tabla} '
                       f"{plazo} FOR EACH ROW EXECUTE FUNCTION edu_{funcion}('{tipo}')")


def retirar(apps, editor):
    if editor.connection.vendor != 'postgresql':
        return
    for tabla, funcion, _ in TRIGGERS:
        editor.execute(f'DROP TRIGGER {funcion} ON financiacion_educativa_{tabla}')
    for tabla in INMUTABLES:
        editor.execute(f'DROP TRIGGER proteger_historial ON financiacion_educativa_{tabla}')
    for funcion in ('proteger_historial', 'cuadrar_lineas', 'cotejar_aplicacion', 'resolver_reporte'):
        editor.execute(f'DROP FUNCTION edu_{funcion}()')


class Migration(migrations.Migration):
    dependencies = [('financiacion_educativa', '0043_limite_ingreso')]
    operations = [migrations.RunPython(instalar, retirar)]
