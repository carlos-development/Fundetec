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
    consecutive = 0
    for _ in range(8):
        try:
            if command('curl', '-fsS', '--max-time', '3', '-o', '/dev/null',
                       '-w', '%{http_code}', url) == '200':
                consecutive += 1
                if consecutive == 3:
                    return
            else:
                consecutive = 0
        except RuntimeError:
            consecutive = 0
        time.sleep(.35)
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


def guards(prefix, units):
    old = os.environ['WINDOW_OLD_TIMER']
    require(re.fullmatch('[a-z0-9-]+[.]timer', old)
            and old != prefix + '-open.timer'
            and prop(old) == 'inactive' and not prop(old, 'Job')
            and prop(old, 'UnitFileState') not in ('enabled', 'enabled-runtime'),
            'Calendario anterior armado')
    for unit in units:
        if unit.endswith('.timer'):
            continue
        if unit == os.environ['WINDOW_WEB']:
            require('gate.py --web' in prop(unit, 'ExecStartPost'), 'Web sin sonda')
        else:
            require('gate.py ' in prop(unit, 'ExecStart')
                    and prop(unit, 'Type') == ('oneshot' if unit[:-8] + '.timer' in units else 'notify'),
                    'Falta barrera de ejecución')


def start(prefix, state, units, hold):
    require(not state.exists(), 'Ventana previa sin cerrar')
    close, rescue = timers(prefix)
    require(prop(prefix + '-capture.service') in ('inactive', 'failed'), 'Captura activa')
    require(prop(prefix + '-capture.timer') == 'inactive', 'Disparo armado')
    require(all(prop(u, 'LoadState') == 'loaded' for u in units), 'Unidad no cargada')
    guards(prefix, units)
    expected = status(units)
    require(all(s in ('active', 'inactive') for s in expected.values()), 'Estado inestable')
    require(all(expected[u[:-6] + '.service'] == 'inactive'
                for u in units if u.endswith('.timer')), 'Recordatorios en curso')
    require(release() == os.environ['WINDOW_SHA'], 'Versión no aprobada')
    health()
    system('start', prefix + '-probe.service')
    require(expected[os.environ['WINDOW_WEB']] == 'active', 'Web no activa')
    permit = gate(prefix)
    require(permit.is_file(), 'Falta permiso inicial')
    info = dict(before=expected, hold=hold, sha=release(), deadline=close, rescue=rescue,
                phase='draining', web=os.environ['WINDOW_WEB'])
    save(state, info)
    permit.unlink()
    barrier(prefix)
    system('stop', *(u for u in units if u.endswith('.timer')))
    system('start', prefix + '-jobs.service')
    contain(units)
    require(release() == info['sha'], 'Cambio de versión')
    require(time.time() < close - 5, 'Tiempo insuficiente')
    info['phase'] = 'drained'
    save(state, info)
    if not hold:
        system('start', prefix + '-capture.timer')
        due = prop(prefix + '-capture.timer', 'NextElapseUSecRealtime')
        require(time.time() < int(command('date', '-d', due, '+%s')) < close,
                'Disparo fuera de ventana')
    print('Escritores drenados', flush=True)


def gate(prefix):
    return Path('/var/lib') / (prefix + '-control') / 'open'


def barrier(prefix, *, local=False):
    require(not gate(prefix).exists(), 'Consumo habilitado')
    if local:
        return
    url = os.environ['WINDOW_BARRIER']
    require(url.startswith(('https://', 'http://127.0.0.1:'))
            and command('curl', '-sS', '--max-time', '3', '-o', '/dev/null',
                        '-w', '%{http_code}', url) == '503', 'Entrada sin bloquear')


def idle(u):
    return (prop(u) in ('inactive', 'failed') and not prop(u, 'Job')
            and (u.endswith('.timer') or
                 prop(u, 'MainPID') == prop(u, 'ControlPID') == '0'))


def contain(units):
    # A stop transaction replaces pending start jobs. Check actual completion,
    # even if systemctl reported failure or timed out.
    for _attempt in range(3):
        try:
            system('stop', '--no-block', *units)
        except (RuntimeError, subprocess.TimeoutExpired):
            pass
        for _ in range(30):
            if all(idle(u) for u in units):
                print('Contención comprobada', flush=True)
                return
            time.sleep(.35)
    raise RuntimeError('Contención incompleta. Mantener barrera y escalar')


def live(unit, auxiliary):
    pid = prop(unit, 'MainPID')
    require(pid.isdigit() and int(pid) and prop(unit) == 'active', 'Servicio no activo')
    if auxiliary:
        require(prop(unit, 'Type') == 'notify' and prop(unit, 'StatusText') == 'Esperando apertura',
                'Auxiliar sin barrera')
    else:
        require('gate.py --web' in prop(unit, 'ExecStartPost'), 'Falta sonda de web')
    return pid


def reopen(prefix, state, info):
    before = info['before']
    web = os.environ['WINDOW_WEB']
    require(info['web'] == web and before[web] == 'active' and
            set(before) == set(os.environ['BACKUP_WRITER_UNITS'].split()), 'Fotografía distinta')
    guards(prefix, before)
    barrier(prefix)
    require(all(idle(u) for u in before), 'Drenaje incompleto')
    system('start', prefix + '-probe.service')
    info['phase'] = 'reopening'
    save(state, info)
    pids = {}
    for u in [web] + [u for u, s in before.items()
                      if u != web and s == 'active' and u.endswith('.service')]:
        barrier(prefix)
        system('start', u, timeout=40)
        pids[u] = live(u, u != web)
        if u == web:
            health()
    for u, s in before.items():
        if s == 'active' and u.endswith('.timer'):
            require('gate.py' in prop(u[:-6] + '.service', 'ExecStart'), 'Timer sin barrera')
            system('start', u)
    health()
    require(status(before) == before and all(live(u, u != web) == pid for u, pid in pids.items())
            and info['sha'] == release(), 'Cambio durante reapertura')
    barrier(prefix)
    # One atomic commit for ingress and consumers. Both paths must share a filesystem.
    state.replace(gate(prefix))


def close_window(prefix, state, authorize):
    if not state.exists():
        return
    info = json.loads(state.read_text())
    for component in ('capture.timer', 'capture.service', 'prior.service', 'acl.service'):
        unit = prefix + '-' + component
        system('stop', unit)
        require(idle(unit), 'Captura no detenida')
    if info['phase'] != 'drained':
        # Independent rescue after SIGKILL, including an interrupted initial drain.
        gate(prefix).unlink(missing_ok=True)
        contain(info['before'])
        info['phase'] = 'drained'
        save(state, info)
    require(not info['hold'] or authorize, 'Transición pendiente de validación')
    require(info['sha'] == release() == os.environ['WINDOW_SHA'], 'Versión incierta')
    try:
        reopen(prefix, state, info)
    except BaseException:
        if state.exists():
            contain(info['before'])
            info['phase'] = 'drained'
            save(state, info)
        raise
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
            with open(os.environ['WINDOW_RELEASE_LOCK'], 'a') as deployment:
                try:
                    fcntl.flock(deployment, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    require(any(prop(prefix + '-' + mode + '.service') == 'activating'
                                for mode in ('open', 'hold')), 'Release ocupado')
                close_window(prefix, state, action == 'resume')
        else:
            raise ValueError('Acción no permitida')


if __name__ == '__main__':
    main(sys.argv[1])
