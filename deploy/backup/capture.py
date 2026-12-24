"""Entrypoint for the restricted unit only."""

import json
import sys
import os

import window

import fundetec_backup
import reader


def main():
    try:
        prefix = os.environ['WINDOW_PREFIX']
        reader.require(any(window.prop(prefix + '-' + action + '.service') == 'activating'
                           for action in ('open', 'hold')), 'Coordinador inactivo')
        window.timers(prefix)
        window.barrier(prefix, local=True)
        reader.require(window.release() == os.environ['WINDOW_SHA'], 'Versión inesperada')
        result = fundetec_backup.create_backup(reader=reader)
    except Exception as error:
        # No libpq diagnostics, paths, arguments or private filenames.
        message = str(error) if isinstance(error, fundetec_backup.BackupError) else type(error).__name__
        sys.exit('Captura no publicada. ' + message)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
