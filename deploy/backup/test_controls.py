"""Fast contract checks. Does not open a connection or operate systemd."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import capture
import probe
import reader
import render_units
import window
from fundetec_backup import BackupError
from render_hba import render


class Controls(unittest.TestCase):
    def test_expected_ledger_mode(self):
        from types import SimpleNamespace
        for mode in ('off', 'ordinary', '', 'unknown'):
            for master in (True, False):
                for ordinary in (True, False):
                    env = dict(WINDOW_LEDGER_MODE=mode,
                               FINANCIACION_EDUCATIVA_LIBRO_ENABLED=str(master),
                               FINANCIACION_EDUCATIVA_LIBRO_ORDINARIO=str(ordinary))
                    with self.subTest(**env), patch.dict(os.environ, env, clear=True):
                        permitted = (mode, master, ordinary) in {
                            ('off', False, False), ('ordinary', True, True), ('ordinary', False, True)}
                        if not permitted:
                            with self.assertRaises(BackupError):
                                probe.check_ledger()
                            continue
                        probe.check_ledger(SimpleNamespace(**{
                            k: v == 'True' for k, v in env.items()}))
                        for name in list(env)[1:]:
                            with patch.dict(os.environ, {name: 'invalid'}), self.assertRaises(BackupError):
                                probe.check_ledger()
                            with self.assertRaises(BackupError):
                                probe.check_ledger(SimpleNamespace(**{
                                    k: (v == 'True') != (k == name) for k, v in env.items()}))

    def test_closed_by_default(self):
        hba = render('ledger', 'own', 'ddl', 'app', 'dump').splitlines()[1:-1]
        self.assertEqual(hba[:3], [
            'local ledger ddl,dump scram-sha-256',
            'host ledger app 127.0.0.1/32 scram-sha-256',
            'host ledger app ::1/128 scram-sha-256',
        ])
        self.assertEqual(len(hba), 9)
        for line in hba[3:]:
            self.assertIn('own,ddl,app,dump', line)
            self.assertTrue(line.endswith(' reject'))

    def test_invalid_hba(self):
        for bad in ('samegroup', 'pg_read_all_data', 'all', 'a,b', 'x\nhost', 'ddl'):
            with self.assertRaises(ValueError):
                render('ledger', 'own', 'ddl', bad, 'dump')

    def test_no_implicit_service_or_passfile(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            file = root / 'pg_service.conf'
            file.write_text('[copy]\nhost=/socket\nuser=dump\ndbname=ledger\nport=5432\n')
            pw = root / 'pgpass'
            pw.write_text('/socket:5432:ledger:dump:placeholder\n')
            file.chmod(0o600)
            with patch.dict(os.environ, dict(CREDENTIALS_DIRECTORY=folder,
                    BACKUP_PG_SERVICE='copy', BACKUP_PG_USER='dump', BACKUP_PG_DBNAME='ledger',
                    BACKUP_PG_HOST='/socket', BACKUP_PG_PORT='5432', PGPASSWORD='unused')):
                pw.chmod(0o640)
                with self.assertRaises(BackupError):
                    reader.connection()
                pw.chmod(0o600)
                env = reader.connection()
                self.assertNotIn('PGPASSWORD', env)
                self.assertIn('default_transaction_read_only=on', env['PGOPTIONS'])
                file.write_text(file.read_text() + 'hostaddr=127.0.0.1\n')
                with self.assertRaises(BackupError):
                    reader.connection()

    def test_no_publication_without_coordinator(self):
        with patch.dict(os.environ, WINDOW_PREFIX='isolated'), patch.object(
                window, 'prop', return_value='failed'), patch.object(
                capture.fundetec_backup, 'create_backup') as package:
            with self.assertRaises(SystemExit):
                capture.main()
            package.assert_not_called()

    def test_wrong_runtime(self):
        with patch.dict(os.environ, DATABASE_URL='postgresql://other@localhost/ledger',
                        WINDOW_LOGIN='app'), patch.object(probe.subprocess, 'run') as query:
            with self.assertRaises(BackupError):
                probe.check()
            query.assert_not_called()

    def test_timers_and_identities(self):
        units = render_units.render('sample', '/bin', '/app', '/config', 'copy', 'app',
                                    '/bin/python3', 'vault', {'rescue': '*-*-* 22:32:00 UTC'})
        self.assertIn('Persistent=false', units['sample-rescue.timer'])
        self.assertIn('User=copy', units['sample-capture.service'])
        self.assertIn('User=app', units['sample-probe.service'])
        self.assertNotIn('pgpass', units['sample-open.service'])
        self.assertIn('RuntimeDirectoryMode=0700', units['sample-capture.service'])
        self.assertIn('install -m 0600', units['sample-capture.service'])

    def test_uncertain_transition_stays_closed(self):
        with TemporaryDirectory() as folder:
            state = Path(folder) / 'window.json'
            window.save(state, {'hold': True, 'phase': 'drained'})
            with patch.object(window, 'system') as ctl, patch.object(
                    window, 'idle', return_value=True):
                with self.assertRaisesRegex(RuntimeError, 'pendiente'):
                    window.close_window('sample', state, False)
                self.assertTrue(state.exists())
                self.assertTrue(all(c.args[0] == 'stop' for c in ctl.call_args_list))

    def test_guard_rejects_previous_calendar(self):
        with patch.dict(os.environ, WINDOW_OLD_TIMER='previous.timer'), patch.object(
                window, 'prop', return_value='active'):
            with self.assertRaises(RuntimeError):
                window.guards('isolated', [])

    def test_block_unprotected_auxiliary(self):
        with patch.dict(os.environ, WINDOW_OLD_TIMER='previous.timer', WINDOW_WEB='web.service'), \
                patch.object(window, 'prop', side_effect=['inactive', '', 'disabled', 'manage.py']):
            with self.assertRaisesRegex(RuntimeError, 'barrera'):
                window.guards('isolated', ['worker.service'])

    def test_reopen_rollback(self):
        for failure in ('probe', 'web', 'health', 'worker', 'timer'):
            with self.subTest(failure=failure), TemporaryDirectory() as folder:
                self.failed_reopen(Path(folder), failure)

    def failed_reopen(self, root, failure):
        state = root / 'window.json'
        before = {'web.service': 'active', 'worker.service': 'active',
                  'clock.timer': 'active', 'clock.service': 'inactive'}
        window.save(state, dict(before=before, web='web.service', sha='abc', phase='drained', hold=True))
        started = []

        def control(action, *args, **kwargs):
            if action == 'start':
                unit = args[0]
                if not unit.endswith('probe.service'):
                    started.append(unit)
                if failure in unit:
                    raise RuntimeError(failure)
            if action == 'stop':
                for unit in args:
                    if unit in started:
                        started.remove(unit)

        with patch.dict(os.environ, WINDOW_WEB='web.service', WINDOW_SHA='abc',
                        BACKUP_WRITER_UNITS=' '.join(before)), \
                patch.object(window, 'release', return_value='abc'), \
                patch.object(window, 'guards'), patch.object(window, 'barrier'), \
                patch.object(window, 'idle', side_effect=lambda u: u not in started), \
                patch.object(window, 'system', side_effect=control), \
                patch.object(window, 'live', return_value='123'), \
                patch.object(window, 'prop', return_value='gate.py'), \
                patch.object(window, 'health', side_effect=RuntimeError('health')
                             if failure == 'health' else None):
            with self.assertRaisesRegex(RuntimeError, failure):
                window.close_window('isolated', state, True)
            self.assertTrue(state.exists())
            self.assertEqual(started, [])

    def test_multiple_links_rejected(self):
        from fundetec_backup import private_entries
        with TemporaryDirectory() as folder:
            tree = Path(folder)
            (tree / 'one').touch()
            (tree / 'two').hardlink_to(tree / 'one')
            with self.assertRaises(BackupError):
                list(private_entries(tree))

    def test_prior_is_distinct_and_no_reader_fallback(self):
        units = render_units.render('sample', '/bin', '/app', '/config', 'copy', 'app',
                                    '/bin/python3', 'vault', {})
        prior = units['sample-prior.service']
        capture_unit = units['sample-capture.service']
        self.assertIn('prior.py', prior)
        self.assertNotIn('pgpass', prior)
        self.assertNotIn('prior.py', capture_unit)
        self.assertIn('Requires=sample-acl.service', capture_unit)


if __name__ == '__main__':
    unittest.main()
