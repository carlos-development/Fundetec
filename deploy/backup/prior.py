"""Pre-transfer extraction only. No password, dynamic command or reader fallback."""
import json
import os
from pathlib import Path
import pwd
import re
import subprocess

from fundetec_backup import BackupError, create_backup, quiet_window
from reader import NO_JOBS, require
import window


class Peer:
    def __init__(self):
        self.prefix = os.environ['WINDOW_PREFIX']
        self.user = os.environ['WINDOW_PEER']
        self.old = os.environ['WINDOW_LEGACY']
        self.db = os.environ['WINDOW_DATABASE']
        for name in (self.db, self.old, self.user):
            require(re.fullmatch('[a-z][a-z0-9_]{2,62}', name), 'Identificador inválido')
        self.unix = pwd.getpwnam(self.user)
        require(self.unix.pw_uid != 0, 'UID no permitido')

    def connection(self):
        socket = os.environ['BACKUP_PG_HOST']
        port = os.environ['BACKUP_PG_PORT']
        require(socket.startswith('/') and port.isdigit(), 'Socket no local')
        return dict(PATH=os.environ['PATH'], PGUSER=self.user, PGHOST=socket,
                    PGPORT=port, PGDATABASE=self.db, PGCONNECT_TIMEOUT='4',
                    PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=50000')

    def child(self, pg, args, output=subprocess.PIPE):
        result = subprocess.run(args, env=pg, cwd='/', user=self.unix.pw_uid,
                                group=self.unix.pw_gid, extra_groups=(), timeout=100,
                                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL)
        require(result.returncode == 0, 'Falló extracción peer')
        if result.stdout:
            return result.stdout.decode().strip()

    def guard(self):
        state = Path('/var/lib') / (self.prefix + '-control') / 'window.json'
        info = json.loads(state.read_text())
        require(info['hold'] and info['phase'] == 'drained'
                and window.prop(self.prefix + '-hold.service') == 'activating'
                and info['sha'] == window.release() == os.environ['WINDOW_SHA']
                and set(info['before']) == set(os.environ['BACKUP_WRITER_UNITS'].split()),
                'Se requiere hold drenado del release')
        window.timers(self.prefix)
        window.barrier(self.prefix, local=True)
        quiet_window(info['before'])

    def verify(self, pg):
        self.guard()
        # Authentication is additionally pinned in the inspected local HBA.
        result = self.child(pg, ['psql', '-XAtw', '-v', 'ON_ERROR_STOP=1', '-c', f"""
            SELECT current_user=session_user AND current_user='{self.user}'
              AND current_database()='{self.db}' AND inet_server_addr() IS NULL
              AND current_setting('port')='{pg["PGPORT"]}'
              AND current_setting('transaction_read_only')='on'
              AND current_setting('server_version_num')::int/10000=16
              AND (SELECT rolsuper FROM pg_roles WHERE rolname=current_user)
              AND (SELECT pg_get_userbyid(datdba)='{self.old}' FROM pg_database
                   WHERE datname=current_database())
              AND NOT EXISTS (SELECT FROM pg_class WHERE relnamespace='public'::regnamespace
                   AND relowner<>'{self.old}'::regrole)
              AND (SELECT max(left(name,4)) FROM public.django_migrations
                   WHERE app='financiacion_educativa')='0041'
              AND NOT EXISTS (SELECT FROM public.financiacion_educativa_controlpilotolibro WHERE activo)
              AND NOT EXISTS (SELECT FROM pg_stat_activity WHERE datname=current_database()
                   AND backend_type='client backend' AND pid<>pg_backend_pid())
              AND NOT EXISTS (SELECT FROM pg_prepared_xacts WHERE database=current_database())
              AND {NO_JOBS}
        """])
        require(result == 't', 'Origen peer o propiedad no autorizados')

    quiet = verify

    def server(self, pg):
        return self.child(pg, ['psql', '-XAtw', '-c',
                               "SELECT inet_server_addr() IS NULL, current_setting('server_version_num')"])

    def dump(self, pg, destination):
        self.verify(pg)
        with destination.open('xb') as out:
            self.child(pg, ['pg_dump', '-w', '-Fc', '--no-owner', '--no-acl'], out)
        self.verify(pg)
        print('Extracción peer por socket con UID separado. Propiedad anterior comprobada.', flush=True)


if __name__ == '__main__':
    try:
        print(json.dumps(create_backup(reader=Peer())))
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc, BackupError) else 'Captura previa denegada') from None
