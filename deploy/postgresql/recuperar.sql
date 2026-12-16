\set ON_ERROR_STOP on
-- Alternativa de conexión previa sin devolver propiedad. DBA, solo con servicios drenados.
BEGIN;
SELECT set_config('gov.old', :'legacy', true) AS legacy, set_config('gov.run', :'runtime', true) AS runner,
       set_config('gov.db', :'target', true) AS db, set_config('gov.toggle', :'mode', true) AS mode \gset cfg_
DO $$
DECLARE
    db name:=current_database();
    old name:=current_setting('gov.old');
    app name:=current_setting('gov.run');
BEGIN
    IF db<>current_setting('gov.db') OR current_setting('gov.toggle') NOT IN ('fallback','normal')
       OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname=app AND shobj_description(oid,'pg_authid')='Fundetec GOV '||db)
       OR EXISTS (SELECT FROM pg_stat_activity WHERE datname=db AND pid<>pg_backend_pid() AND backend_type='client backend')
       OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname=old AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
       OR EXISTS (SELECT FROM pg_auth_members WHERE (member=old::regrole AND roleid<>app::regrole)
                  OR roleid=old::regrole OR member=app::regrole)
       OR has_database_privilege(old,db,'CREATE,TEMP') OR has_schema_privilege(old,'public','CREATE')
       OR EXISTS (SELECT FROM pg_class WHERE relnamespace='public'::regnamespace AND relowner=old::regrole)
    THEN RAISE EXCEPTION 'Revisar destino, conexiones y roles'; END IF;
    IF current_setting('gov.toggle')='fallback' THEN
        EXECUTE format('GRANT %I TO %I WITH INHERIT TRUE, SET FALSE',app,old);
        EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I',db,old);
    ELSE
        EXECUTE format('REVOKE %I FROM %I',app,old);
        EXECUTE format('REVOKE ALL ON DATABASE %I FROM %I',db,old);
    END IF;
END $$;
COMMIT;
