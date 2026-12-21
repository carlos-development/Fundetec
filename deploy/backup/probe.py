"""Check the web process environment using a new read-only session."""

import os
import subprocess
import sys
from urllib.parse import unquote, urlsplit

from reader import require


def check(jobs=False):
    url = urlsplit(os.environ['DATABASE_URL'])
    user = unquote(url.username)
    db = unquote(url.path[1:])
    require(url.scheme in ('postgres', 'postgresql') and not url.query and not url.fragment
            and url.hostname in ('127.0.0.1', '::1', 'localhost')
            and user == os.environ['WINDOW_LOGIN'] and db == os.environ['WINDOW_DATABASE']
            and (url.port or 5432) == int(os.environ['WINDOW_PORT']), 'Destino inesperado')
    require(os.getenv('FINANCIACION_EDUCATIVA_LIBRO_ENABLED', 'false').lower()
            in ('false', 'off', '0', 'no'), 'Libro activo')
    sql = """
        SELECT session_user=current_user AND current_setting('transaction_read_only')='on'
          AND NOT EXISTS (SELECT FROM financiacion_educativa_controlpilotolibro WHERE activo)
          AND (SELECT max(left(name,4)) FROM django_migrations
               WHERE app='financiacion_educativa')='0041'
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
