"""Backstop for competing allocators. No historical updates or data copies."""
from django.db import migrations


def instalar(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute('''
        CREATE FUNCTION financiacion_validar_disponible() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            ingreso uuid;
            recibido numeric;
            aplicado numeric;
        BEGIN
            IF TG_ARGV[0] = 'legacy' THEN
                ingreso := NEW.conciliacion_id;
            ELSE
                ingreso := NEW.ingreso_id;
            END IF;
            SELECT monto_recibido INTO STRICT recibido
              FROM financiacion_educativa_conciliacionrecaudoeducativo
             WHERE id = ingreso FOR UPDATE;
            SELECT COALESCE(SUM(CASE WHEN tipo='COMPENSATION' THEN -1 ELSE 1 END
                                * (capital + intereses)), 0) INTO aplicado
              FROM financiacion_educativa_movimientolibroeducativo
             WHERE ingreso_id = ingreso;
            IF TG_ARGV[0] = 'legacy' THEN
                IF EXISTS (SELECT 1 FROM financiacion_educativa_movimientolibroeducativo WHERE ingreso_id = ingreso)
                    OR NEW.capital_aplicado + NEW.interes_aplicado <> recibido THEN
                    RAISE EXCEPTION 'Aplicación íntegra incompatible con el ingreso' USING ERRCODE='23514';
                END IF;
            ELSE
                IF EXISTS (SELECT 1 FROM financiacion_educativa_aplicacioncuotaeducativa WHERE conciliacion_id = ingreso) THEN
                    RAISE EXCEPTION 'Ingreso aplicado anteriormente' USING ERRCODE='23514';
                END IF;
                IF NEW.tipo = 'COMPENSATION' THEN
                    IF NOT EXISTS (
                        SELECT 1 FROM financiacion_educativa_movimientolibroeducativo
                         WHERE id=NEW.compensa_id AND ingreso_id=ingreso AND tipo <> 'COMPENSATION'
                           AND capital=NEW.capital AND intereses=NEW.intereses AND importe=NEW.importe
                           AND fotografia_id=NEW.fotografia_id AND secuencia=NEW.secuencia-1
                    ) THEN
                        RAISE EXCEPTION 'Compensación incompatible' USING ERRCODE='23514';
                    END IF;
                    aplicado := aplicado - NEW.capital - NEW.intereses;
                ELSE
                    IF NEW.importe > recibido - aplicado THEN
                        RAISE EXCEPTION 'Importe superior al disponible' USING ERRCODE='23514';
                    END IF;
                    aplicado := aplicado + NEW.capital + NEW.intereses;
                END IF;
                IF aplicado < 0 OR aplicado > recibido THEN
                    RAISE EXCEPTION 'Saldo inválido del ingreso' USING ERRCODE='23514';
                END IF;
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER libro_disponible BEFORE INSERT ON financiacion_educativa_movimientolibroeducativo
        FOR EACH ROW EXECUTE FUNCTION financiacion_validar_disponible('libro');
        CREATE TRIGGER cuota_disponible BEFORE INSERT ON financiacion_educativa_aplicacioncuotaeducativa
        FOR EACH ROW EXECUTE FUNCTION financiacion_validar_disponible('legacy');
    ''')


def retirar(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute('''
            DROP TRIGGER cuota_disponible ON financiacion_educativa_aplicacioncuotaeducativa;
            DROP TRIGGER libro_disponible ON financiacion_educativa_movimientolibroeducativo;
            DROP FUNCTION financiacion_validar_disponible();
        ''')


class Migration(migrations.Migration):
    dependencies = [('financiacion_educativa', '0042_consolidar_recaudos')]
    operations = [migrations.RunPython(instalar, retirar)]
