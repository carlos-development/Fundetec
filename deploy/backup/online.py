"""Copia PG16 en línea. Sólo la unidad con el descriptor del bloqueo de despliegue."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import reader
from fundetec_backup import BackupError, run, sha256
from online_catalog import Session, controls, documents, validate_sequences
from reader import require


def opened(directory, key, size):
    parts = key.split('/')
    require(all(p not in ('', '.', '..') and '\\' not in p for p in parts), 'Ruta no admitida')
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with ExitStack() as stack:
        for part in parts[:-1]:
            directory = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            stack.callback(os.close, directory)
        fd = os.open(parts[-1], flags, dir_fd=directory)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != size:
        os.close(fd)
        raise BackupError('Objeto privado inválido')
    return os.fdopen(fd, 'rb')


def export(pg, root, stack, work):
    streams = {}
    with Session(pg) as query:
        directory = os.open(root, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            # La primera consulta fija el corte. No soltar hasta tener cada inodo.
            fcntl.flock(directory, fcntl.LOCK_SH)
            snapshot, cut, version = query("""SELECT json_build_array(pg_export_snapshot(),
                statement_timestamp(),current_setting('server_version_num'))""")
            require(re.fullmatch('[0-9A-Fa-f-]+', snapshot), 'Corte inválido')
            refs = documents(query)
            for key, (_, size) in refs.items():
                streams[key] = stack.enter_context(opened(directory, key, size))
        finally:
            os.close(directory)
        enough = sum(v[1] for v in refs.values()) + query('SELECT pg_database_size(current_database())')
        require(shutil.disk_usage(work).free > 2 * enough + 192 * 1024**2
                and shutil.disk_usage(os.environ['STATE_DIRECTORY']).free > 2 * enough + 512 * 1024**2,
                'Espacio insuficiente')
        checks = controls(query)
        validate_sequences(query, checks['sequences'])
        dump = work/'database.dump'
        result = subprocess.run(
            ['pg_dump', '-w', '-Fc', '--no-owner', '--no-acl', '--lock-wait-timeout=5s',
             '--snapshot=' + snapshot, '--file', str(dump)],
            env=pg, timeout=100, stderr=subprocess.DEVNULL)
        require(result.returncode == 0 and query('SELECT 1') == 1, 'Volcado o exportador interrumpido')
    run('pg_restore', '--exit-on-error', '--file=/dev/null', str(dump), env=pg)
    return streams, dict(format=1, created_utc=cut, postgres_server_version_num=int(version),
                         controls=checks, objects=refs)


def verify_archive(archive, manifest):
    expected = set(manifest) | {'SHA256SUMS.json'}
    with tarfile.open(archive, 'r:gz') as source:
        for member in source:
            require(member.isfile() and member.name in expected, 'Entrada desconocida')
            expected.remove(member.name)
            with source.extractfile(member) as stream:
                if member.name == 'SHA256SUMS.json':
                    require(json.load(stream) == manifest, 'Manifiesto inconsistente')
                else:
                    require(hashlib.file_digest(stream, 'sha256').hexdigest() == manifest[member.name],
                            'No coincide la huella de un objeto')
    require(not expected, 'Paquete incompleto')


def pack(work, streams, metadata):
    (work/'metadata.json').write_text(json.dumps(metadata, sort_keys=True), encoding='utf8')
    archive = work/'backup.tar.gz'
    manifest = {}
    with tarfile.open(archive, 'w:gz') as out:
        for name in ('metadata.json', 'database.dump'):
            manifest[name] = sha256(work/name)
            out.add(work/name, arcname=name)
        for key, stream in streams.items():
            info = tarfile.TarInfo('private/' + key)
            manifest[info.name], info.size = metadata['objects'][key]
            info.mode = 0o600
            out.addfile(info, stream)
        path = work/'SHA256SUMS.json'
        path.write_text(json.dumps(manifest, sort_keys=True), encoding='utf8')
        out.add(path, arcname=path.name)
    verify_archive(archive, manifest)
    return archive


def encrypt(work, archive, destination):
    gnupg = work/'gnupg'
    gnupg.mkdir(mode=0o700)
    recipient = os.environ['BACKUP_GPG_FINGERPRINT']
    require(re.fullmatch('[A-Fa-f0-9]{40}|[A-Fa-f0-9]{64}', recipient), 'Destinatario inválido')
    gpg = ['gpg', '--batch', '--no-tty', '--no-autostart', '--homedir', str(gnupg)]
    run(*gpg, '--import', str(Path(os.environ['CREDENTIALS_DIRECTORY'])/'recipient.asc'))
    run(*gpg, '--trust-model', 'always', '--recipient', recipient,
        '--output', str(destination), '--encrypt', str(archive))
    require(destination.stat().st_size > 0, 'Cifrado vacío')


def release():
    return run('git', '--no-optional-locks', '-c', f'safe.directory={Path.cwd()}', 'rev-parse', 'HEAD')


def sync(path):
    with path.open('rb') as stream:
        os.fsync(stream.fileno())


def main():
    os.umask(0o077)
    require(os.environ.get('LISTEN_PID') == str(os.getpid()) and os.environ.get('LISTEN_FDS') == '1'
            and os.environ.get('LISTEN_FDNAMES') == 'release', 'Falta bloqueo de mantenimiento')
    fcntl.flock(3, fcntl.LOCK_EX | fcntl.LOCK_NB)
    require(not any(Path(p).exists() for p in os.environ['ONLINE_BARRIERS'].split()),
            'Hay una ventana pendiente')
    ref = os.environ['WINDOW_SHA']
    environment = os.environ['BACKUP_ENVIRONMENT']
    require(environment in ('production', 'staging', 'test') and release() == ref, 'Versión inesperada')
    root = Path(os.environ['BACKUP_PRIVATE_ROOT'])
    state = Path(os.environ['STATE_DIRECTORY'])
    require(all(p.is_absolute() and p.resolve(strict=True) == p for p in (root, state))
            and not root.is_relative_to(state) and not state.is_relative_to(root), 'Raíces inválidas')
    pg = reader.connection()
    pg.update(PGCLIENTENCODING='UTF8', PGAPPNAME='fundetec_online')
    reader.verify(pg)
    version = run('pg_dump', '--version', env=pg)
    require(re.search(r'\b16\.', version), 'Se requiere pg_dump 16')
    name = f'fundetec-{environment}-online-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    with TemporaryDirectory(dir=os.environ['RUNTIME_DIRECTORY']) as tmp, \
            TemporaryDirectory(dir=state, prefix='.pending-') as pending:
        work = Path(tmp)
        with ExitStack() as stack:
            streams, meta = export(pg, root, stack, work)
            meta.update(environment=environment, release=ref)
            archive = pack(work, streams, meta)
        publish = Path(pending)/name
        publish.mkdir()
        output = publish/(name+'.tar.gz.gpg')
        encrypt(work, archive, output)
        digest = sha256(output)
        side = output.with_suffix('.gpg.sha256')
        side.write_text(f'{digest}  {output.name}\n', encoding='ascii')
        sync(output)
        sync(side)
        require(release() == ref and sha256(output) == digest, 'Cambio durante la captura')
        for folder in (publish, state):
            if folder == state:
                publish.rename(state/name)
            fd = os.open(folder, os.O_DIRECTORY | os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    print(json.dumps(dict(bundle=name, sha256=digest, files=len(streams), cut=meta['created_utc'])))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # El journal no debe recibir rutas privadas ni diagnósticos de libpq.
        print('<3>ERROR respaldo en línea:', str(exc) if isinstance(exc, BackupError)
              else type(exc).__name__, file=sys.stderr)
        sys.exit(1)
