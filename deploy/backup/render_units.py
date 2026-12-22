"""Render into a new review directory. No installation or systemctl calls."""

import argparse
from pathlib import Path
import re


def render(prefix, code, work, config, user, app_user, python, state, times):
    for value in (prefix, user, app_user, state):
        if not re.fullmatch('[a-z][a-z0-9_-]{1,48}', value):
            raise ValueError('Nombre inválido')
    for path in (code, work, config, python):
        if not re.fullmatch('/[a-zA-Z0-9_./-]+', path) or '..' in Path(path).parts:
            raise ValueError('Ruta inválida')
    if user == 'root' or app_user == 'root' or user == app_user:
        raise ValueError('Las conexiones no se ejecutan como root')
    units = {}
    for action in ('open', 'hold', 'resume', 'close', 'rescue', 'capture', 'probe', 'jobs', 'prior', 'acl', 'undo'):
        name = f'{prefix}-{action}'
        unit = f"""[Service]
Type=oneshot
WorkingDirectory={work}
UMask=0077
KillMode=control-group
TimeoutStopSec=30
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
"""
        if action == 'capture':
            unit = f'[Unit]\nRequires={prefix}-acl.service\nAfter={prefix}-acl.service\nConditionPathExists=/var/lib/{prefix}-control/window.json\n' + unit
            unit += f"""User={user}
RestrictAddressFamilies=AF_UNIX
EnvironmentFile={config}/backup.env
Environment=WINDOW_PREFIX={prefix}
StateDirectory={state}
StateDirectoryMode=0700
RuntimeDirectory={name}
RuntimeDirectoryMode=0700
TimeoutStartSec=300
"""
            for file in ('pg_service.conf', 'pgpass', 'recipient.asc'):
                unit += f'LoadCredential={file}:{config}/{file}\n'
                unit += f'ExecStartPre=/usr/bin/install -m 0600 %d/{file} %t/{name}/{file}\n'
            unit += (f'ExecStart=/usr/bin/env CREDENTIALS_DIRECTORY=%t/{name} '
                     f'/usr/bin/python3 -B {code}/capture.py\n')
        elif action == 'prior':
            unit += f"""EnvironmentFile={config}/backup.env
EnvironmentFile={config}/prior.env
Environment=WINDOW_PREFIX={prefix}
StateDirectory={prefix}-before
StateDirectoryMode=0700
RestrictAddressFamilies=AF_UNIX
LoadCredential=recipient.asc:{config}/recipient.asc
TimeoutStartSec=300
ExecStart=/usr/bin/python3 -B {code}/prior.py
"""
        elif action in ('acl', 'undo'):
            unit += f"""EnvironmentFile={config}/backup.env
Environment=WINDOW_PREFIX={prefix} WINDOW_WEB_UNIX={app_user} WINDOW_READER_UNIX={user}
TimeoutStartSec=60
ExecStart=/usr/bin/python3 -B {code}/private_acl.py {'sync' if action == 'acl' else 'undo'}
"""
            # Only this unit may change ACL metadata on the reviewed private tree.
            unit = unit.replace('ProtectSystem=strict', 'ProtectSystem=full')
        elif action in ('probe', 'jobs'):
            unit += f"""User={app_user}
EnvironmentFile={config}/application.env
EnvironmentFile={config}/probe.env
TimeoutStartSec=30
ExecStart={python} -B {code}/probe.py {action}
"""
        else:
            unit += f"""StateDirectory={prefix}-control
StateDirectoryMode=0711
EnvironmentFile={config}/window.env
Environment=WINDOW_PREFIX={prefix}
ReadWritePaths=/run/lock
TimeoutStartSec=3900
ExecStart=/usr/bin/python3 -B {code}/window.py {action}
"""
        units[name + '.service'] = unit
    for action, calendar in times.items():
        if action not in ('open', 'capture', 'close', 'rescue') or not re.fullmatch(
                r'(?:\*-\*-\*|\d{4}-\d{2}-\d{2}) \d\d:\d\d:\d\d (?:UTC|America/Bogota)', calendar):
            raise ValueError('Calendario inválido')
        units[f'{prefix}-{action}.timer'] = f"""[Timer]
OnCalendar={calendar}
AccuracySec=1s
Persistent=false
Unit={prefix}-{action}.service

[Install]
WantedBy=timers.target
"""
    return units


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ('prefix', 'code', 'work', 'config', 'user', 'app_user', 'python', 'state'):
        cli.add_argument('--' + key, required=True)
    cli.add_argument('output', type=Path)
    args = vars(cli.parse_args())
    output = args.pop('output')
    files = render(**args, times={
        label: f'*-*-* 22:{minute}:00 America/Bogota'
        for label, minute in [('open', 20), ('capture', 23), ('close', 30), ('rescue', 32)]
    })
    output.mkdir(mode=0o700)
    for filename, contents in files.items():
        (output / filename).write_text(contents)
