"""Linux POSIX ACL reconciliation on a drained, dedicated private tree."""
import errno
import json
import os
from pathlib import Path
import pwd
import stat
import struct
import sys

from reader import require
from fundetec_backup import quiet_window
import window

ACCESS = 'system.posix_acl_access'
DEFAULT = 'system.posix_acl_default'
OWNER, USER, GROUP, MASK, OTHER = 1, 2, 4, 16, 32
ANY = 0xffffffff


def decode(fd, key):
    try:
        raw = os.getxattr(fd, key)
    except OSError as error:
        if error.errno == errno.ENODATA:
            return {}
        raise
    require(raw[:4] == struct.pack('<I', 2), 'ACL desconocida')
    return {(tag, uid): bits for tag, bits, uid in struct.iter_unpack('<HHI', raw[4:])}


def encode(entries):
    return struct.pack('<I', 2) + b''.join(
        struct.pack('<HHI', tag, bits, uid) for (tag, uid), bits in sorted(entries.items()))


def reconcile(fd, key, uid, remove):
    info = os.fstat(fd)
    directory = stat.S_ISDIR(info.st_mode)
    entries = decode(fd, key)
    if not entries and remove:
        return
    base = {(OWNER, ANY), (GROUP, ANY), (OTHER, ANY)}
    named = (USER, uid)
    # Refuse unrelated ACLs. Never widen a masked group to grant the reader.
    if entries:
        require(set(entries) == base | {named, (MASK, ANY)}, 'ACL ajena al manifiesto')
        group = entries[GROUP, ANY] & entries[MASK, ANY]
        owner, other = entries[OWNER, ANY], entries[OTHER, ANY]
    else:
        owner, group, other = ((info.st_mode >> bit) & 7 for bit in (6, 3, 0))
        if key == DEFAULT:
            access = decode(fd, ACCESS)
            if access:
                group = access[GROUP, ANY] & access[MASK, ANY]
    if remove and key == DEFAULT:
        os.removexattr(fd, key)
        return
    result = {(OWNER, ANY): owner, (GROUP, ANY): group, (OTHER, ANY): other}
    if not remove:
        read = 5 if directory else 4
        result[named] = read
        result[MASK, ANY] = group | read
    os.setxattr(fd, key, encode(result))
    require(os.fstat(fd).st_uid == info.st_uid, 'Propiedad cambió')


def walk(fd, device, owner, uid, remove, apply):
    info = os.fstat(fd)
    directory = stat.S_ISDIR(info.st_mode)
    require(info.st_uid == owner and owner != uid and info.st_dev == device
            and (directory or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)),
            'Objeto ajeno o enlace no permitido')
    for key in ([ACCESS, DEFAULT] if directory else [ACCESS]):
        entries = decode(fd, key)
        require(not entries or set(entries) == {(OWNER, ANY), (GROUP, ANY), (OTHER, ANY),
                (USER, uid), (MASK, ANY)}, 'ACL previa no gestionada')
        if apply:
            reconcile(fd, key, uid, remove)
    count = 1
    if directory:
        for name in os.listdir(fd):
            child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            try:
                count += walk(child, device, owner, uid, remove, apply)
            finally:
                os.close(child)
    return count


def main(action):
    require(action in ('sync', 'undo'), 'Acción inválida')
    prefix = os.environ['WINDOW_PREFIX']
    state = Path('/var/lib') / (prefix + '-control') / 'window.json'
    info = json.loads(state.read_text())
    require(info['phase'] == 'drained' and (action == 'sync' or info['hold'])
            and info['sha'] == window.release() == os.environ['WINDOW_SHA'], 'Ventana inválida')
    window.barrier(prefix)
    quiet_window(info['before'])
    path = Path(os.environ['BACKUP_PRIVATE_ROOT'])
    require(path.is_absolute() and path.resolve(strict=True) == path
            and len(path.parts) >= 3, 'Ruta no admitida')
    reader = pwd.getpwnam(os.environ['WINDOW_READER_UNIX'])
    owner = pwd.getpwnam(os.environ['WINDOW_WEB_UNIX'])
    require(reader.pw_uid and owner.pw_uid and
            owner.pw_gid not in os.getgrouplist(reader.pw_name, reader.pw_gid), 'Grupo incompatible')
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for apply in (False, True):
            n = walk(fd, os.fstat(fd).st_dev, owner.pw_uid, reader.pw_uid,
                     action == 'undo', apply)
        print('ACL verificadas sobre', n, 'entradas')
    finally:
        os.close(fd)


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except Exception as exc:
        raise SystemExit('ACL no completada: ' + type(exc).__name__) from None
