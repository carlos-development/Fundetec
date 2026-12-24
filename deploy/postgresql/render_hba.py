"""Render a PostgreSQL 16 HBA prefix. Never edit or reload a running cluster."""

import argparse
import re


def render(database, owner, maintenance, runtime, reader):
    roles = (owner, maintenance, runtime, reader)
    for name in (database, *roles):
        if (not re.fullmatch(r'[a-z][a-z0-9_]{2,62}', name)
                or name.startswith('pg_') or name in {
                    'all', 'public', 'postgres', 'replication', 'sameuser',
                    'samegroup', 'samerole', 'template0', 'template1',
                }):
            raise ValueError('Identificador no permitido')
    if len(set(roles)) != 4:
        raise ValueError('Las identidades deben ser distintas')
    group = ','.join(roles)
    rules = [
        '# BEGIN Fundetec. Antes de cualquier otra regla o include.',
        f'local {database} {maintenance},{reader} scram-sha-256',
        f'host {database} {runtime} 127.0.0.1/32 scram-sha-256',
        f'host {database} {runtime} ::1/128 scram-sha-256',
    ]
    # "all" does not match physical replication.
    for target in ('replication', 'all'):
        rules.extend([
            f'local {target} {group} reject',
            f'host {target} {group} 0.0.0.0/0 reject',
            f'host {target} {group} ::/0 reject',
        ])
    return '\n'.join([*rules, '# END Fundetec'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for param in ('database', 'owner', 'maintenance', 'runtime', 'reader'):
        parser.add_argument('--' + param, required=True)
    print(render(**vars(parser.parse_args())))
