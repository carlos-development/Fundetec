"""Service entrypoint. Defer only the command handler until a single root commit."""
import os
from pathlib import Path
import socket
import sys
import time

import probe
from window import gate, require


COMMANDS = {
    'procesar_cola_educativa',
    'procesar_comprobantes_educativos',
    'procesar_outbox_educativo',
    'programar_recordatorios_solicitudes_educativas',
}


def connection_check():
    from django.db import connection
    from django.conf import settings

    require(not settings.FINANCIACION_EDUCATIVA_LIBRO_ENABLED, 'Libro activo')
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT current_user=session_user, current_user, current_database(),
                       current_setting('port'), inet_server_addr() IN ('127.0.0.1','::1'),
                       NOT pg_is_in_recovery()
            """)
            require(cursor.fetchone() == (True, os.environ['WINDOW_LOGIN'],
                    os.environ['WINDOW_DATABASE'], os.environ['WINDOW_PORT'], True, True),
                    'Conexión Django no prevista')
    finally:
        connection.close()


def wait_for_commit():
    permit = gate(os.environ['WINDOW_PREFIX'])
    address = os.environ.pop('NOTIFY_SOCKET', '')
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
            channel.connect(address.replace('@', '\0', 1) if address.startswith('@') else address)
            channel.sendall(b'READY=1\nSTATUS=Esperando apertura')
    while not permit.is_file():
        time.sleep(.2)


def main(argv):
    import django
    from django.conf import settings
    from django.core.management import ManagementUtility

    sys.path.insert(0, str(Path.cwd()))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aprobado_web.settings')
    django.setup()
    probe.check()
    if argv == ['--web']:
        connection_check()
        return
    require(argv and argv[0] in COMMANDS, 'Comando fuera del inventario')
    if argv[0] == 'procesar_cola_educativa':
        require(settings.FINANCIACION_EDUCATIVA_AUTOMATION_ENABLED, 'Worker deshabilitado')
    if argv[0] == 'procesar_comprobantes_educativos':
        require(settings.FINANCIACION_EDUCATIVA_RECAUDOS_ENABLED, 'Escáner deshabilitado')
    sys.argv = ['manage.py', *argv]
    command = ManagementUtility(sys.argv).fetch_command(argv[0])
    handler = command.handle

    def guarded(*args, **kwargs):
        connection_check()
        wait_for_commit()
        return handler(*args, **kwargs)

    # Argument parsing and Django system checks run before READY. A freshly
    # imported instance runs its original handler only after the root commit.
    command.handle = guarded
    command.run_from_argv(sys.argv)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception:
        sys.exit('Servicio educativo bloqueado o interrumpido')
