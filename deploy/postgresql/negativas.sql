\set ON_ERROR_STOP on
-- Solo laboratorio. La conexión debe usar la identidad de ejecución real.
BEGIN;
SET LOCAL lock_timeout='1s';
SELECT set_config('gov.owner', :'owner', true) AS own, set_config('gov.maint', :'maint', true) AS migr,
       set_config('gov.run', :'runtime', true) AS runner \gset cfg_
DO $$
DECLARE
    table_name text:='public.financiacion_educativa_movimientolibroeducativo';
    q text;
    n int:=0;
BEGIN
    IF current_database() !~ '^gov04_[a-z0-9_]+$' OR session_user<>current_user
        OR current_user<>current_setting('gov.run') OR (SELECT rolsuper FROM pg_roles WHERE rolname=current_user)
        OR NOT EXISTS (SELECT FROM public.financiacion_educativa_movimientolibroeducativo)
    THEN RAISE EXCEPTION 'Se requiere laboratorio poblado y login restringido'; END IF;
    FOREACH q IN ARRAY ARRAY[
        'TRUNCATE '||table_name||' CASCADE',
        'ALTER TABLE '||table_name||' ADD COLUMN qa_probe int',
        'DROP TABLE '||table_name||' CASCADE',
        'ALTER TABLE '||table_name||' DISABLE TRIGGER USER',
        format('ALTER TABLE %s OWNER TO %I',table_name,current_user),
        format('SET ROLE %I',current_setting('gov.owner')),
        format('SET ROLE %I',current_setting('gov.maint')),
        format('GRANT %I TO %I',current_setting('gov.owner'),current_user),
        'SET session_replication_role=replica',
        'CREATE TABLE public.qa_probe(id integer)',
        'CREATE TEMP TABLE qa_temp(id integer)',
        'CREATE SCHEMA qa_probe',
        'CREATE FUNCTION public.qa_fn() RETURNS int LANGUAGE SQL AS ''SELECT 1''',
        'UPDATE '||table_name||' SET capital=0',
        'DELETE FROM '||table_name,
        'UPDATE public.financiacion_educativa_linealibroeducativo SET importe=1',
        'DELETE FROM public.financiacion_educativa_linealibroeducativo',
        'UPDATE public.financiacion_educativa_conciliacionrecaudoeducativo SET monto_recibido=1',
        'DELETE FROM public.django_migrations'
    ] LOOP
        n:=n+1;
        BEGIN
            EXECUTE q;
            RAISE EXCEPTION 'Se permitió indebidamente el caso %', n;
        EXCEPTION WHEN insufficient_privilege THEN
            RAISE NOTICE 'Prueba % rechazada con %', n,SQLSTATE;
        END;
    END LOOP;
    BEGIN
        UPDATE public.financiacion_educativa_movimientolibroeducativo SET id=id;
        RAISE EXCEPTION 'Falta protección de id';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'Identidad protegida con %',SQLSTATE;
    END;
END $$;
ROLLBACK;
