"""Render separate release units, retaining the restricted capture environment."""
import datetime as dt
import re


def render(prefix, work, config, modules, capture, close, rescue):
    if not re.fullmatch('[a-z][a-z0-9-]{1,48}', prefix):
        raise ValueError('Prefijo')
    for path in (work, config, modules):
        if not re.fullmatch('/[a-zA-Z0-9_./-]+', path) or '..' in path.split('/'):
            raise ValueError('Ruta')
    if not 0 < close < rescue:
        raise ValueError('Orden de cierres')
    if (capture.count('[Service]') != 1 or 'User=' not in capture or 'User=root' in capture
            or 'RestrictAddressFamilies=AF_UNIX' not in capture
            or capture.count(modules + '/capture.py') != 1
            or 'LoadCredential=pgpass:' not in capture):
        raise ValueError('Unidad de lectura inesperada')
    name = prefix + '-deploy'
    body = capture[capture.index('[Service]'):]
    copy = body.replace(modules + '/capture.py', modules + '/release_gate.py copy')
    trigger = '/var/lib/' + prefix + '-control/deployment.json'
    files = {name + '-copy.service': '[Unit]\nConditionPathExists=' + trigger + '\n' + copy}
    for suffix, action in (('', 'freeze'), ('-resume', 'resume'),
                           ('-close', 'contain'), ('-rescue', 'contain')):
        files[name + suffix + '.service'] = f"""[Service]
Type=oneshot
WorkingDirectory={work}
EnvironmentFile={config}/window.env
EnvironmentFile={config}/release.env
Environment=WINDOW_PREFIX={prefix}
UMask=0077
KillMode=control-group
TimeoutStartSec=3900
TimeoutStopSec=30
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/run/lock /var/lib/{prefix}-control
ExecStart=/usr/bin/python3 -B {modules}/release_gate.py {action}
"""
    for k, due in (('close', close), ('rescue', rescue)):
        date = dt.datetime.fromtimestamp(due, dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
        files[f'{name}-{k}.timer'] = f"""[Timer]
OnCalendar={date}
AccuracySec=1s
Persistent=false
Unit={name}-{k}.service
"""
    return files
