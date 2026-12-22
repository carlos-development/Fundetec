"""Render entry guards for the audited set of Django commands. Offline only."""

import argparse
from pathlib import Path
import re

from gate import COMMANDS


def render(prefix, code, config, interpreter, reminders):
    if not re.fullmatch('[a-z][a-z0-9-]{1,48}', prefix):
        raise ValueError('Prefijo inválido')
    for path in (code, config, interpreter):
        if not re.fullmatch('/[a-zA-Z0-9_./-]+', path) or '..' in Path(path).parts:
            raise ValueError('Ruta inválida')
    if not isinstance(reminders, int) or reminders <= 0:
        raise ValueError('Lote inválido')
    header = (f'[Service]\nEnvironmentFile={config}/probe.env\n'
              f'Environment=WINDOW_PREFIX={prefix}\n')
    gate = f'{interpreter} -B {code}/gate.py'
    files = {'web.conf': header + f'ExecStartPost={gate} --web\n'}
    for command in sorted(COMMANDS):
        action = command
        if command == 'programar_recordatorios_solicitudes_educativas':
            action += f' --batch-size {reminders}'
            kind = 'Type=oneshot\n'
        else:
            kind = 'Type=notify\nNotifyAccess=main\n'
        files[command + '.conf'] = header + kind + f'ExecStart=\nExecStart={gate} {action}\n'
    return files


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('prefix', 'code', 'config', 'interpreter'):
        parser.add_argument('--' + option, required=True)
    parser.add_argument('--reminders', required=True, type=int)
    parser.add_argument('destination', type=Path)
    args = vars(parser.parse_args())
    target = args.pop('destination')
    files = render(**args)
    target.mkdir(mode=0o700)
    for name, body in files.items():
        (target / name).write_text(body)
