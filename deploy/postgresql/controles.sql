DO $$
DECLARE
    app name := current_setting('gov.run');
    reader name := current_setting('gov.backup');
    own name := current_setting('gov.owner');
    migr name := current_setting('gov.maint');
BEGIN
    IF has_database_privilege(reader,current_database(),'CREATE,TEMP')
        OR has_schema_privilege(reader,'public','CREATE')
        OR NOT has_database_privilege(reader,current_database(),'CONNECT')
        OR EXISTS (SELECT FROM pg_class c WHERE relnamespace='public'::regnamespace AND
                   CASE WHEN relkind='S' THEN NOT has_sequence_privilege(reader,oid,'SELECT')
                     OR has_sequence_privilege(reader,oid,'USAGE,UPDATE')
                   WHEN relkind='r' THEN NOT has_table_privilege(reader,oid,'SELECT')
                     OR has_table_privilege(reader,oid,'TRIGGER,TRUNCATE,INSERT,DELETE,UPDATE,REFERENCES')
                     OR has_any_column_privilege(reader,oid,'INSERT,UPDATE')
                   ELSE false END)
        OR has_database_privilege(app,current_database(),'CREATE,TEMP')
        OR NOT has_database_privilege(app,current_database(),'CONNECT')
        OR NOT has_schema_privilege(app,'public','USAGE')
        OR has_schema_privilege(app,'public','CREATE')
        OR pg_has_role(app,own,'SET') OR pg_has_role(app,migr,'SET')
        OR NOT pg_has_role(migr,own,'SET')
        OR has_parameter_privilege(app,'session_replication_role','SET')
        OR EXISTS (SELECT FROM pg_class c JOIN acl_fundetec a ON a.obj=c.relname
                   WHERE c.relnamespace='public'::regnamespace AND (
                     relowner<>own::regrole OR has_table_privilege(app,c.oid,'TRIGGER,TRUNCATE,REFERENCES,SELECT WITH GRANT OPTION')
                     OR NOT has_table_privilege(app,c.oid,'SELECT')
                     OR has_table_privilege(app,c.oid,'INSERT')<>(position('I' in perfil)>0)
                     OR has_table_privilege(app,c.oid,'UPDATE')<>(position('U' in perfil)>0)
                     OR has_table_privilege(app,c.oid,'DELETE')<>(position('D' in perfil)>0)))
        OR EXISTS (SELECT FROM pg_attribute f JOIN pg_class c ON c.oid=f.attrelid JOIN acl_fundetec a ON a.obj=c.relname
                   WHERE c.relnamespace='public'::regnamespace AND f.attnum>0 AND NOT f.attisdropped AND
                     has_column_privilege(app,c.oid,f.attnum,'UPDATE') <>
                     (position('U' in perfil)>0 OR (perfil='SIL' AND f.attname='id')
                     OR (perfil='SIF' AND f.attname IN ('activa','bloqueada'))))
        OR EXISTS (SELECT FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind='S'
                   AND CASE WHEN relkind='S' THEN has_sequence_privilege(app,oid,'UPDATE,USAGE WITH GRANT OPTION') ELSE false END)
        OR EXISTS (SELECT FROM pg_proc WHERE pronamespace='public'::regnamespace AND
                   (prosecdef OR proowner<>own::regrole OR has_function_privilege(app,oid,'EXECUTE')))
    THEN RAISE EXCEPTION 'Matriz de privilegios efectiva incompatible'; END IF;
END $$;
