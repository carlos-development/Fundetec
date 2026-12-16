\set ON_ERROR_STOP on
-- PostgreSQL 16. Ejecutar con psql -X, credenciales DBA externas.
BEGIN;
SET LOCAL search_path = pg_catalog, pg_temp;
SET LOCAL lock_timeout = '4s';
SELECT set_config('gov.owner', :'owner', true) AS gov_owner, set_config('gov.run', :'runtime', true) AS gov_run,
       set_config('gov.maint', :'maint', true) AS gov_maint, set_config('gov.old', :'legacy', true) AS gov_old,
       set_config('gov.backup', :'backup', true) AS gov_backup,
       set_config('gov.db', :'target', true) AS gov_db \gset cfg_
\ir matriz.sql
DO $$
DECLARE
    own name := current_setting('gov.owner');
    app name := current_setting('gov.run');
    migr name := current_setting('gov.maint');
    old name := current_setting('gov.old');
    reader name := current_setting('gov.backup');
    db name := current_database();
    r name;
    t record;
    grant_list text;
BEGIN
    IF current_setting('server_version_num')::int < 160000 OR current_setting('gov.db') <> db
       OR db IN ('postgres','template0','template1')
       OR (SELECT count(DISTINCT v) FROM unnest(ARRAY[own,app,migr,reader,old]) v) <> 5
       OR EXISTS (SELECT FROM unnest(ARRAY[own,app,migr,reader,old]) v
                  WHERE v::text !~ '^[a-z][a-z0-9_]{2,62}$' OR v::text LIKE 'pg\_%'
                     OR v IN ('postgres','public',session_user))
       OR NOT EXISTS (SELECT FROM pg_database WHERE datname=db AND pg_get_userbyid(datdba) IN (old,own))
    THEN RAISE EXCEPTION 'Identidades o base distintas del inventario'; END IF;
    IF EXISTS (SELECT FROM pg_stat_activity WHERE datname=db AND pid<>pg_backend_pid() AND backend_type='client backend')
    THEN RAISE EXCEPTION 'Drenar las conexiones de la base'; END IF;
    IF EXISTS (SELECT FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname NOT IN ('public','information_schema'))
       OR EXISTS (SELECT FROM pg_namespace WHERE nspname='public' AND pg_get_userbyid(nspowner) NOT IN ('pg_database_owner',own))
       OR EXISTS (SELECT FROM pg_class c LEFT JOIN acl_fundetec m ON m.obj=c.relname
                  WHERE c.relnamespace='public'::regnamespace AND c.relkind NOT IN ('i','S')
                    AND (m.obj IS NULL OR c.relkind<>'r' OR c.relrowsecurity OR pg_get_userbyid(c.relowner) NOT IN (old,own)))
       OR EXISTS (SELECT FROM acl_fundetec WHERE to_regclass(format('public.%I',obj)) IS NULL)
       OR EXISTS (SELECT FROM pg_proc WHERE pronamespace='public'::regnamespace AND
            (prokind<>'f' OR pronargs<>0 OR prorettype<>'trigger'::regtype OR prosecdef
             OR pg_get_userbyid(proowner) NOT IN (old,own) OR proname NOT IN
             ('financiacion_validar_disponible','edu_proteger_historial','edu_resolver_reporte','edu_cotejar_aplicacion','edu_cuadrar_lineas')))
    THEN RAISE EXCEPTION 'Catálogo fuera del manifiesto revisado'; END IF;
    FOREACH r IN ARRAY ARRAY[own,app,migr,reader] LOOP
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN NOINHERIT',r);
            EXECUTE format('COMMENT ON ROLE %I IS %L',r,'Fundetec GOV '||db);
        ELSIF NOT EXISTS (SELECT FROM pg_roles WHERE rolname=r AND shobj_description(oid,'pg_authid')='Fundetec GOV '||db)
        THEN RAISE EXCEPTION 'El rol ya existe fuera de la transición'; END IF;
    END LOOP;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname IN (app,own,migr,reader,old)
            AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls OR (rolname=own AND rolcanlogin)))
       OR EXISTS (SELECT FROM pg_auth_members a JOIN pg_roles u ON u.oid=a.member JOIN pg_roles g ON g.oid=a.roleid
            WHERE (u.rolname IN (app,own,migr,reader,old) OR g.rolname IN (app,own,migr,reader,old))
              AND NOT (u.rolname=migr AND g.rolname=own AND NOT a.admin_option AND NOT a.inherit_option AND a.set_option))
    THEN RAISE EXCEPTION 'Revisar atributos y membresías'; END IF;
    EXECUTE format('ALTER ROLE %I LOGIN NOINHERIT',reader);
    EXECUTE format('ALTER ROLE %I LOGIN NOINHERIT',migr);
    EXECUTE format('ALTER ROLE %I LOGIN NOINHERIT',app);
    EXECUTE format('GRANT %I TO %I WITH INHERIT FALSE, SET TRUE',own,migr);
    EXECUTE format('ALTER DATABASE %I OWNER TO %I',db,own);
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC,%I,%I,%I',db,app,migr,old);
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I,%I,%I',db,app,migr,reader);
    EXECUTE format('ALTER ROLE %I IN DATABASE %I SET role TO %I',migr,db,own);
    EXECUTE format('ALTER ROLE %I IN DATABASE %I SET search_path TO public,pg_temp',app,db);
    EXECUTE format('REVOKE ALL ON SCHEMA public FROM PUBLIC,%I,%I',app,old);
    EXECUTE format('GRANT USAGE ON SCHEMA public TO %I,%I',app,reader);
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC',own);
    IF EXISTS (SELECT FROM pg_default_acl a, LATERAL aclexplode(a.defaclacl) x
               WHERE a.defaclrole=own::regrole AND x.grantee<>a.defaclrole)
    THEN RAISE EXCEPTION 'Privilegios por defecto ajenos al manifiesto'; END IF;
    FOR t IN SELECT * FROM acl_fundetec ORDER BY obj LOOP
        EXECUTE format('ALTER TABLE public.%I OWNER TO %I',t.obj,own);
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,%I,%I',t.obj,app,old);
        EXECUTE format('GRANT SELECT ON public.%I TO %I',t.obj,reader);
        grant_list := 'SELECT';
        IF position('I' in t.perfil)>0 THEN grant_list:=grant_list||',INSERT'; END IF;
        IF position('U' in t.perfil)>0 THEN grant_list:=grant_list||',UPDATE'; END IF;
        IF position('D' in t.perfil)>0 THEN grant_list:=grant_list||',DELETE'; END IF;
        IF position('L' in t.perfil)>0 THEN grant_list:=grant_list||',UPDATE(id)'; END IF;
        IF position('F' in t.perfil)>0 THEN grant_list:=grant_list||',UPDATE(activa,bloqueada)'; END IF;
        EXECUTE format('GRANT %s ON public.%I TO %I',grant_list,t.obj,app);
    END LOOP;
    -- ALTER TABLE mueve las secuencias dependientes. Fallar ante secuencias huérfanas.
    FOR t IN SELECT c.relname,c.relowner,m.perfil FROM pg_class c
        LEFT JOIN pg_depend d ON d.objid=c.oid AND d.classid='pg_class'::regclass
            AND d.refclassid='pg_class'::regclass AND d.deptype IN ('i','a')
        LEFT JOIN pg_class b ON b.oid=d.refobjid
        LEFT JOIN acl_fundetec m ON b.relname=m.obj
        WHERE c.relnamespace='public'::regnamespace AND c.relkind='S'
    LOOP
        IF t.relowner<>own::regrole OR t.perfil IS NULL THEN RAISE EXCEPTION 'Secuencia sin inventariar'; END IF;
        EXECUTE format('REVOKE ALL ON SEQUENCE public.%I FROM PUBLIC,%I,%I',t.relname,app,old);
        EXECUTE format('GRANT SELECT ON SEQUENCE public.%I TO %I',t.relname,reader);
        IF position('I' in t.perfil)>0 THEN
            EXECUTE format('GRANT USAGE ON SEQUENCE public.%I TO %I',t.relname,app);
        END IF;
    END LOOP;
    FOR t IN SELECT proname FROM pg_proc WHERE pronamespace='public'::regnamespace LOOP
        EXECUTE format('ALTER FUNCTION public.%I() OWNER TO %I',t.proname,own);
        EXECUTE format('ALTER FUNCTION public.%I() SET search_path TO pg_catalog,public,pg_temp',t.proname);
        EXECUTE format('REVOKE ALL ON FUNCTION public.%I() FROM PUBLIC,%I,%I',t.proname,app,old);
    END LOOP;
END $$;
\ir controles.sql
COMMIT;
