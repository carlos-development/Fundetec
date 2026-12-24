"""Exclusive release barrier. Does not own or rewrite a backup window."""
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time

import window as w


def inventory():
    prefix = os.environ['WINDOW_PREFIX']
    units = os.environ['BACKUP_WRITER_UNITS'].split()
    w.require(re.fullmatch('[a-z0-9-]+', prefix) and len(set(units)) == len(units)
              and any(u.endswith('.timer') for u in units)
              and all(re.fullmatch(r'fundetec-[a-z0-9.-]+\.(service|timer)', u)
                      for u in units), 'Inventario inválido')
    return prefix, units, w.gate(prefix).parent / 'deployment.json'


def idle_calendar(prefix):
    for suffix in ('open.timer', 'capture.timer', 'close.timer', 'rescue.timer',
                   'open.service', 'hold.service', 'capture.service', 'resume.service'):
        w.require(w.idle(prefix + '-' + suffix), 'Calendario ocupado')


def deadlines(prefix):
    return w.timers(prefix + '-deploy')


def isolated_copy(prefix, units, state):
    import reader
    import fundetec_backup
    w.require(state.is_file() and not (state.parent / 'window.json').exists()
              and w.prop(prefix + '-deploy.service') == 'activating'
              and w.release() == os.environ['WINDOW_SHA'], 'Sin exclusión de despliegue')
    deadlines(prefix)
    w.barrier(prefix, local=True)
    idle_calendar(prefix)
    w.require(all(w.idle(u) for u in units), 'Escritores activos')
    result = fundetec_backup.create_backup(reader=reader)
    print(json.dumps(result))


def stop(prefix, units, state):
    w.gate(prefix).unlink(missing_ok=True)
    w.system('stop', prefix + '-deploy-copy.service', timeout=60)
    w.require(w.idle(prefix + '-deploy-copy.service'), 'Copia aún activa')
    w.contain(units)
    w.barrier(prefix)
    info = json.loads(state.read_text())
    info['phase'] = 'drained'
    w.save(state, info)


def freeze(prefix, units, state):
    close, rescue = deadlines(prefix)
    old, target = (os.environ[k] for k in ('RELEASE_FROM', 'RELEASE_TO'))
    w.require(old != target and all(re.fullmatch('[0-9a-f]{40}', x) for x in (old, target))
              and old == w.release() == os.environ['WINDOW_SHA'], 'Versión inicial')
    idle_calendar(prefix)
    w.guards(prefix, units)
    before = w.status(units)
    web = os.environ['WINDOW_WEB']
    w.require(not state.exists() and w.gate(prefix).is_file()
              and before[web] == 'active' and all(s in ('active', 'inactive') for s in before.values())
              and all(before[u[:-6] + '.service'] == 'inactive'
                      for u in units if u.endswith('.timer')), 'Estado inicial')
    w.health()
    w.system('start', prefix + '-jobs.service')
    w.save(state, dict(before=before, web=web, origin=old, target=target,
                       deadline=close, rescue=rescue, phase='draining'))
    w.gate(prefix).unlink()
    w.barrier(prefix)
    w.system('stop', *(u for u in units if u.endswith('.timer')))
    stop(prefix, units, state)
    w.system('start', prefix + '-jobs.service')


def release(prefix, units, state):
    info = json.loads(state.read_text())
    sha = w.release()
    w.require(info['phase'] == 'drained' and sha in (info['origin'], info['target'])
              and sha == os.environ['WINDOW_SHA']
              and w.idle(prefix + '-deploy-copy.service'), 'Destino inesperado')
    idle_calendar(prefix)
    w.barrier(prefix)
    receipt = state.with_suffix('.checked')
    w.require(receipt.stat().st_uid == 0 and not receipt.stat().st_mode & 0o077
              and receipt.read_text().strip() == sha, 'Falta validación de integridad')
    receipt.unlink()
    w.system('start', prefix + '-jobs.service')
    # Only the independent deployment state is consumed by atomic reopen.
    info['sha'] = sha
    try:
        w.reopen(prefix, state, info)
    except BaseException:
        if state.exists():
            stop(prefix, units, state)
        raise


def main(action):
    os.umask(0o077)
    prefix, units, state = inventory()
    if action == 'copy':
        isolated_copy(prefix, units, state)
        return
    w.require(action in ('freeze', 'resume', 'contain'), 'Acción inesperada')
    with open(os.environ['WINDOW_RELEASE_LOCK'], 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            w.require(action != 'freeze' and w.prop(prefix + '-deploy.service') == 'activating',
                      'Otra intervención activa')
        with state.with_suffix('.lock').open('a') as control:
            fcntl.flock(control, fcntl.LOCK_EX)
            w.require(not (state.parent / 'window.json').exists(), 'Respaldo en curso')
            if action == 'freeze':
                w.require(not state.with_suffix('.checked').exists(), 'Recibo anterior')
                freeze(prefix, units, state)
            elif action == 'resume':
                release(prefix, units, state)
            elif state.exists():
                stop(prefix, units, state)
                state.with_suffix('.checked').unlink(missing_ok=True)
        if action == 'freeze':
            while state.exists():
                time.sleep(1)


if __name__ == '__main__':
    main(sys.argv[1])
