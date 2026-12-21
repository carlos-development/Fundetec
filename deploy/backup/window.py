"""Window controller. Root manages units, never opens PostgreSQL connections."""

import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def command(*args, timeout=60):
    proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    require(proc.returncode == 0, 'Falló ' + args[0])
    return proc.stdout.strip()


def system(*args, timeout=60):
    return command('systemctl', *args, timeout=timeout)


def prop(unit, key='ActiveState'):
    return system('show', unit, '-p', key, '--value')


def health():
    url = os.environ['WINDOW_HEALTH']
    require(url.startswith(('https://', 'http://127.0.0.1:')), 'URL no permitida')
    for _ in range(12):
        try:
            if command('curl', '-fsS', '--max-time', '3', '-o', '/dev/null',
                       '-w', '%{http_code}', url) == '200':
                return
        except RuntimeError:
            pass
        time.sleep(1)
    raise RuntimeError('Salud sin confirmar')


def release():
    return command('git', '--no-optional-locks', '-c', 'safe.directory=' + str(Path.cwd()),
                   'rev-parse', 'HEAD')


def timers(prefix):
    times = []
    for suffix in ('close', 'rescue'):
        unit = prefix + '-' + suffix + '.timer'
        require(prop(unit) == 'active', 'Cierre o rescate desarmado')
        due = prop(unit, 'NextElapseUSecRealtime')
        require(due and due != 'n/a', 'Se requiere calendario explícito')
        times.append(int(command('date', '-d', due, '+%s')))
    require(time.time() + 5 < times[0] < times[1] <= time.time() + 3600,
            'Fuera de ventana')
    return times


def status(units):
    return {u: prop(u) for u in units}


def save(file, data):
    tmp = file.with_suffix('.tmp')
    tmp.write_text(json.dumps(data))
    tmp.replace(file)


def start(prefix, state, units, hold):
    require(not state.exists(), 'Ventana previa sin cerrar')
    close, rescue = timers(prefix)
    require(prop(prefix + '-capture.service') in ('inactive', 'failed'), 'Captura activa')
    require(prop(prefix + '-capture.timer') == 'inactive', 'Disparo armado')
    require(all(prop(u, 'LoadState') == 'loaded' for u in units), 'Unidad no cargada')
    expected = status(units)
    require(all(s in ('active', 'inactive') for s in expected.values()), 'Estado inestable')
    require(all(expected[u[:-6] + '.service'] == 'inactive'
                for u in units if u.endswith('.timer')), 'Recordatorios en curso')
    require(release() == os.environ['WINDOW_SHA'], 'Versión no aprobada')
    health()
    system('start', prefix + '-probe.service')
    save(state, dict(before=expected, hold=hold, sha=release(), deadline=close, rescue=rescue))
    # An independent closure takes over if this process dies after the snapshot.
    clock = [u for u in units if u.endswith('.timer')]
    system('stop', *clock)
    system('start', prefix + '-jobs.service')
    system('stop', *(u for u in units if u.endswith('.service')))
    require(set(status(units).values()) == {'inactive'}, 'Drenaje incompleto')
    require(release() == json.loads(state.read_text())['sha'], 'Cambio de versión')
    require(time.time() < close - 5, 'Tiempo insuficiente')
    if not hold:
        system('start', prefix + '-capture.timer')
        due = prop(prefix + '-capture.timer', 'NextElapseUSecRealtime')
        require(time.time() < int(command('date', '-d', due, '+%s')) < close,
                'Disparo fuera de ventana')
    print('Escritores drenados', flush=True)


def close_window(prefix, state, authorize):
    if not state.exists():
        return
    info = json.loads(state.read_text())
    capture = prefix + '-capture.service'
    system('stop', prefix + '-capture.timer')
    system('stop', capture)
    require(prop(capture) in ('failed', 'inactive')
            and prop(capture, 'MainPID') == prop(capture, 'ControlPID') == '0',
            'Captura no detenida')
    require(not info['hold'] or authorize, 'Transición pendiente de validación')
    require(info['sha'] == release(), 'Versión incierta')
    # Fresh service using the application's actual environment, not the dump login.
    system('start', prefix + '-probe.service')
    for suffix in ('.service', '.timer'):
        active = [u for u, s in info['before'].items() if s == 'active' and u.endswith(suffix)]
        if active:
            system('start', *active)
        if suffix == '.service':
            health()
    require(status(info['before']) == info['before'], 'Estado final diferente')
    state.replace(state.with_suffix('.closed'))
    print('Estado inicial recuperado, HTTP 200', flush=True)


def main(action):
    os.umask(0o077)
    prefix = os.environ['WINDOW_PREFIX']
    require(re.fullmatch('[a-z0-9-]+', prefix), 'Prefijo inválido')
    units = os.environ['BACKUP_WRITER_UNITS'].split()
    require(any(u.endswith('.timer') for u in units)
            and all(re.fullmatch('fundetec-[a-z0-9.-]+[.](service|timer)', u) for u in units),
            'Inventario inválido')
    state = Path(os.environ['STATE_DIRECTORY']) / 'window.json'
    if action in ('open', 'hold'):
        with open(os.environ['WINDOW_RELEASE_LOCK'], 'a') as deployment:
            fcntl.flock(deployment, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with state.with_suffix('.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                start(prefix, state, units, action == 'hold')
            while state.exists():
                time.sleep(1)
        return
    with state.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action in ('close', 'rescue', 'resume'):
            close_window(prefix, state, action == 'resume')
        else:
            raise ValueError('Acción no permitida')


if __name__ == '__main__':
    main(sys.argv[1])
