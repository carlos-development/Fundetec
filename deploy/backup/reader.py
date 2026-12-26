"""Dedicated PG16 backup connection. No ambient libpq settings or fallback."""

import configparser
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import time

from fundetec_backup import BackupError, run


def require(ok, message):
    if not ok:
        raise BackupError(message)


def connection():
    directory = Path(os.environ['CREDENTIALS_DIRECTORY'])
    service = os.environ['BACKUP_PG_SERVICE']
    expected = {field: os.environ['BACKUP_PG_' + field.upper()]
                for field in ('user', 'dbname', 'host', 'port')}
    for field in ('user', 'dbname'):
        require(re.fullmatch('[a-z][a-z0-9_]{2,62}', expected[field]), 'Identidad inválida')
    require(re.fullmatch(r'/[\w/.-]+', expected['host'])
            and '..' not in Path(expected['host']).parts
            and re.fullmatch('[0-9]{1,5}', expected['port']), 'Socket inválido')
    config = configparser.ConfigParser(interpolation=None, strict=True)
    service_file = directory / 'pg_service.conf'
    passfile = directory / 'pgpass'
    for path in (service_file, passfile):
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                and not info.st_mode & 0o077, 'Credencial sin protección')
    with service_file.open() as src:
        config.read_file(src)
    require(config.sections() == [service] and not config.defaults()
            and dict(config[service]) == expected, 'Servicio libpq inesperado')
    entries = passfile.read_text().splitlines()
    fields = entries[0].split(':', 4) if len(entries) == 1 else []
    require(len(fields) == 5 and fields[0] in (expected['host'], 'localhost')
            and fields[1:4] == [expected['port'], expected['dbname'], expected['user']]
            and fields[4], 'Passfile ambiguo')
    # Explicit values also prevent implicit peer login with the OS identity.
    return dict(PATH=os.environ['PATH'], PGHOST=expected['host'], PGPORT=expected['port'],
                PGDATABASE=expected['dbname'], PGUSER=expected['user'],
                PGSERVICE=service, PGSERVICEFILE=str(service_file), PGPASSFILE=str(passfile),
                PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=50000',
                PGCONNECT_TIMEOUT='5')


def query(pg, sql):
    return run('psql', '-XAtw', '-v', 'ON_ERROR_STOP=1', '-c', sql, env=pg)


def server(pg):
    return query(pg, "SELECT inet_server_addr() IS NULL, current_setting('server_version_num')")


# Release financiero. Nunca aceptar un estado intermedio de la migración.
SCHEMA_SQL = """(
    SELECT count(*) = 5 AND count(*) FILTER (WHERE name IN (
        '0041_unificar_recaudos_correos', '0042_consolidar_recaudos',
        '0043_limite_ingreso', '0044_integridad_recaudos',
        '0045_convenio_indefinido'
    )) = 5
    FROM public.django_migrations
    WHERE app = 'financiacion_educativa' AND name >= '0041'
) AND (
    SELECT count(*) = 1 AND bool_and(id = 1 AND NOT activo AND ingreso_designado_id IS NULL)
    FROM public.financiacion_educativa_controlpilotolibro
) AND (
    SELECT NOT attnotnull FROM pg_attribute
    WHERE attrelid = 'public.financiacion_educativa_conveniorepartointereseducativo'::regclass
      AND attname = 'vigente_hasta' AND NOT attisdropped
) AND (
    SELECT count(*) = 131
    FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'
) AND (
    SELECT count(*) = 18
    FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
    WHERE c.relnamespace = 'public'::regnamespace
      AND NOT t.tgisinternal AND t.tgenabled = 'O'
)"""


def verify(pg):
    # Names are restricted to bare identifiers by connection().
    ok = query(pg, f"""
        SELECT current_user=session_user AND current_user='{pg["PGUSER"]}'
          AND current_database()='{pg["PGDATABASE"]}' AND inet_server_addr() IS NULL
          AND current_setting('transaction_read_only')='on'
          AND current_setting('server_version_num')::int/10000=16
          AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
          AND NOT has_database_privilege(current_database(),'CREATE,TEMP')
          AND NOT has_schema_privilege('public','CREATE')
          AND NOT has_parameter_privilege('session_replication_role','SET')
          AND NOT EXISTS (SELECT FROM pg_roles WHERE rolname<>current_user
                          AND pg_has_role(oid,'MEMBER,SET,USAGE'))
          AND NOT EXISTS (SELECT FROM pg_class WHERE relnamespace='public'::regnamespace
             AND (relowner=current_user::regrole OR CASE relkind
                 WHEN 'r' THEN has_table_privilege(oid,'UPDATE,DELETE,INSERT,TRUNCATE,TRIGGER,REFERENCES')
                   OR has_any_column_privilege(oid,'UPDATE,INSERT')
                 WHEN 'S' THEN has_sequence_privilege(oid,'UPDATE,USAGE')
                 ELSE false END))
          AND {SCHEMA_SQL}
        FROM pg_roles WHERE rolname=current_user
    """)
    require(ok == 't', 'Identidad, acceso o esquema no admitido')


NO_JOBS = """NOT EXISTS (SELECT FROM financiacion_educativa_outboxcorreoeducativo WHERE estado='SENDING')
        AND NOT EXISTS (SELECT FROM financiacion_educativa_procesofirmaeducativa WHERE estado='SENDING')
        AND NOT EXISTS (SELECT FROM financiacion_educativa_procesoautomatizacioneducativa
                        WHERE lease_vence_en>clock_timestamp())
        AND NOT EXISTS (SELECT FROM financiacion_educativa_intentoescaneodocumento
                        WHERE estado='STARTED' AND finalizado_en IS NULL)
        AND NOT EXISTS (SELECT FROM financiacion_educativa_intentoescaneorecaudo
                        WHERE estado='STARTED' AND finalizado_en IS NULL)"""


def quiet(pg):
    require(query(pg, """
        SELECT NOT EXISTS (SELECT FROM pg_stat_activity WHERE datname=current_database()
           AND backend_type='client backend' AND pid<>pg_backend_pid())
        AND NOT EXISTS (SELECT FROM pg_prepared_xacts WHERE database=current_database())
        AND """ + NO_JOBS + """
        """) == 't', 'Sesiones o trabajos pendientes')


def dump(pg, destination):
    verify(pg)
    quiet(pg)
    marker = 'fundetec_dump_' + secrets.token_hex(12)
    # A fresh marker belongs only to the child. Do not publish an unobserved dump.
    with subprocess.Popen(['pg_dump', '-w', '-Fc', '--no-owner', '--no-acl',
                           '--file', str(destination)], env=dict(pg, PGAPPNAME=marker),
                          stderr=subprocess.DEVNULL) as child:
        try:
            deadline = time.monotonic() + 10
            while child.poll() is None and time.monotonic() < deadline:
                found = query(pg, f"""
                    SELECT count(*)=1 AND bool_and(a.usesysid=current_user::regrole
                     AND a.datname=current_database() AND a.client_addr IS NULL
                     AND a.usesysid<>d.datdba AND NOT r.rolsuper)
                    FROM pg_stat_activity a JOIN pg_database d ON a.datid=d.oid
                    JOIN pg_roles r ON a.usesysid=r.oid
                    WHERE a.application_name='{marker}' AND a.backend_type='client backend'
                """)
                if found == 't':
                    print('pg_dump: lector verificado en pg_stat_activity, socket local, sin propiedad', flush=True)
                    break
                time.sleep(.02)
            else:
                raise BackupError('Volcado sin identidad comprobada')
            require(child.wait(timeout=90) == 0, 'Falló pg_dump')
        finally:
            if child.poll() is None:
                child.kill()
    quiet(pg)
