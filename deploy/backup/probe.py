"""Check the web process environment using a new read-only session."""

import os
import subprocess
import sys
from urllib.parse import unquote, urlsplit

from reader import SCHEMA_SQL, require


def check_ledger(settings=None):
    """Compare the root-owned profile to the application and Django switches."""
    def flag(suffix):
        value = os.getenv('FINANCIACION_EDUCATIVA_LIBRO_' + suffix, 'false').strip().lower()
        require(value in ('1', 'true', 'on', 'yes', 'si', 'sí', '0', 'false', 'off', 'no'),
                'Indicador de Libro inválido')
        return value in ('1', 'true', 'on', 'yes', 'si', 'sí')

    profile = os.getenv('WINDOW_LEDGER_MODE')
    master, ordinary = flag('ENABLED'), flag('ORDINARIO')
    # With ordinary routing pinned, switching only the master off is a safe pause.
    require((profile == 'off' and not master and not ordinary)
            or (profile == 'ordinary' and ordinary), 'Estado del Libro no autorizado')
    if settings is not None:
        require(settings.FINANCIACION_EDUCATIVA_LIBRO_ENABLED is master
                and settings.FINANCIACION_EDUCATIVA_LIBRO_ORDINARIO is ordinary,
                'Indicadores efectivos de Django incompatibles')


def check(jobs=False):
    url = urlsplit(os.environ['DATABASE_URL'])
    user = unquote(url.username)
    db = unquote(url.path[1:])
    require(url.scheme in ('postgres', 'postgresql') and not url.query and not url.fragment
            and url.hostname in ('127.0.0.1', '::1', 'localhost')
            and user == os.environ['WINDOW_LOGIN'] and db == os.environ['WINDOW_DATABASE']
            and (url.port or 5432) == int(os.environ['WINDOW_PORT']), 'Destino inesperado')
    check_ledger()
    sql = f"""
        SELECT session_user=current_user AND current_setting('transaction_read_only')='on'
          AND {SCHEMA_SQL}
          AND (SELECT NOT rolsuper FROM pg_roles WHERE rolname=current_user)
    """
    if jobs:
        from reader import NO_JOBS
        sql += ' AND ' + NO_JOBS
    # Linux anonymous file, inherited only by psql. Never pass the DSN as argv.
    password = unquote(url.password)
    require(password and not any(c in password for c in '\r\n'), 'Clave inválida')
    escaped = password.replace('\\', '\\\\').replace(':', '\\:')
    fd = os.memfd_create('pgpass')
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, ('*:*:*:*:' + escaped + '\n').encode())
        os.lseek(fd, 0, os.SEEK_SET)
        env = dict(PATH=os.environ['PATH'], PGHOST=url.hostname, PGUSER=user,
                   PGDATABASE=db, PGPORT=str(url.port or 5432), PGCONNECT_TIMEOUT='4',
                   PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=7000',
                   PGPASSFILE=f'/proc/self/fd/{fd}')
        result = subprocess.run(['psql', '-XAtw', '-v', 'ON_ERROR_STOP=1', '-c', sql],
                                pass_fds=(fd,), env=env, capture_output=True, timeout=15)
        require(result.returncode == 0 and result.stdout.strip() == b't', 'Conexión no verificada')
    finally:
        os.close(fd)


if __name__ == '__main__':
    try:
        check(sys.argv[1] == 'jobs')
    except Exception:
        sys.exit('Conexión o drenaje no verificado')
