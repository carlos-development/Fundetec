\set ON_ERROR_STOP on
-- Ejecutar desde cada conexión candidata, sin identidad de mantenimiento.
BEGIN READ ONLY;
SET LOCAL search_path = pg_catalog;
SELECT set_config('gov.run', :'runtime', true) AS runner,
       set_config('gov.db', :'target', true) AS db \gset cfg_
DO $$
DECLARE
    expected integer;
    routines integer;
    triggers integer;
BEGIN
    IF current_database()<>current_setting('gov.db') OR current_user<>current_setting('gov.run')
        OR session_user<>current_user OR has_database_privilege(current_database(),'CREATE,TEMP')
        OR has_parameter_privilege('session_replication_role','SET')
        OR EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
                   (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
        OR EXISTS (SELECT FROM pg_roles WHERE rolname<>current_user AND
                   (pg_has_role(oid,'SET') OR pg_has_role(oid,'USAGE') OR pg_has_role(oid,'MEMBER')))
        OR EXISTS (SELECT FROM pg_namespace WHERE has_schema_privilege(oid,'CREATE'))
        OR EXISTS (SELECT FROM pg_class WHERE relnamespace='public'::regnamespace AND
             (relowner=current_user::regrole OR (relkind='r' AND
             (NOT has_table_privilege(oid,'SELECT') OR has_table_privilege(oid,'TRUNCATE,TRIGGER,REFERENCES')))
             OR CASE WHEN relkind='S' THEN has_sequence_privilege(oid,'UPDATE') ELSE false END))
        OR EXISTS (SELECT FROM pg_proc WHERE pronamespace='public'::regnamespace AND
             (prosecdef OR has_function_privilege(oid,'EXECUTE')))
    THEN RAISE EXCEPTION 'Identidad de ejecución o permisos no válidos'; END IF;
    CASE (SELECT max(left(name,4)) FROM public.django_migrations WHERE app='financiacion_educativa')
        WHEN '0041' THEN expected:=130; routines:=0; triggers:=0;
        WHEN '0044' THEN expected:=131; routines:=5; triggers:=18;
        WHEN '0045' THEN
            IF NOT EXISTS (SELECT FROM public.django_migrations WHERE app='financiacion_educativa'
                           AND name='0045_convenio_indefinido')
               OR NOT EXISTS (SELECT FROM pg_attribute
                              WHERE attrelid='public.financiacion_educativa_conveniorepartointereseducativo'::regclass
                              AND attname='vigente_hasta' AND NOT attnotnull AND NOT attisdropped)
            THEN RAISE EXCEPTION 'Convenio indefinido sin validar'; END IF;
            expected:=131; routines:=5; triggers:=18;
        ELSE RAISE EXCEPTION 'Etapa sin validar';
    END CASE;
    IF (SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind='r')<>expected
       OR (SELECT count(*) FROM pg_proc WHERE pronamespace='public'::regnamespace)<>routines
       OR (SELECT count(*) FROM pg_trigger g JOIN pg_class c ON c.oid=g.tgrelid WHERE
            c.relnamespace='public'::regnamespace AND NOT g.tgisinternal AND g.tgenabled='O')<>triggers
       OR EXISTS (SELECT FROM pg_constraint WHERE connamespace='public'::regnamespace AND NOT convalidated)
    THEN RAISE EXCEPTION 'Catálogo o integridad distintos del ensayo'; END IF;
END $$;
SELECT current_setting('transaction_read_only') AS lectura,
       count(*) FILTER (WHERE relkind='r') AS tablas,
       count(*) FILTER (WHERE relkind='S') AS secuencias,
       count(*) FILTER (WHERE relowner=current_user::regrole) AS objetos_propios
FROM pg_class WHERE relnamespace='public'::regnamespace;
ROLLBACK;
