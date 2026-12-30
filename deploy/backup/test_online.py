"""Pruebas locales sin ninguna identidad del servidor."""
import hashlib
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

from fundetec_backup import BackupError
from online import opened, pack, verify_archive
from online_catalog import canonical, validate_sequences
from online_restore import extract


class CorteTests(unittest.TestCase):
    def setUp(self):
        import os
        self.addCleanup(self._do_close)
        self.stack = ExitStack()
        self.dir = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.fd = os.open(self.dir, os.O_DIRECTORY | os.O_RDONLY)
        self.stack.callback(os.close, self.fd)
        self.path = self.dir/'version'
        self.path.write_bytes(b'old')

    def _do_close(self):
        self.stack.close()

    def test_replacement_and_cleanup_preserve_pinned_bytes(self):
        stream = self.stack.enter_context(opened(self.fd, 'version', 3))
        self.path.unlink()
        self.path.write_bytes(b'new')
        (self.dir/'orphan').write_text('rollback')
        (self.dir/'database.dump').write_bytes(b'PGDMP')
        meta = dict(format=1, release='test', postgres_server_version_num=160016,
                    objects={'version': [hashlib.sha256(b'old').hexdigest(), 3]})
        archive = pack(self.dir, {'version': stream}, meta)
        with archive.open('rb') as src:
            self.assertEqual(extract(src, self.dir/'dest', 'test'), meta)
        self.assertEqual((self.dir/'dest/private/version').read_bytes(), b'old')
        self.assertFalse((self.dir/'dest/private/orphan').exists())
        with self.assertRaises(BackupError):
            verify_archive(archive, {})

    def test_symlinks_traversal_and_hardlinks(self):
        (self.dir/'link').symlink_to(self.path)
        (self.dir/'folder').symlink_to(self.dir)
        (self.dir/'extra').hardlink_to(self.path)
        for key in ['missing', '/version', '../version', 'link', 'folder/version', 'extra']:
            with self.subTest(key=key), self.assertRaises((OSError, BackupError)):
                opened(self.fd, key, 3)

    def test_sequence_fail_closed(self):
        with self.assertRaises(BackupError):
            validate_sequences(lambda sql: 0, [['seq', 'items', 'id', 1, False, 50]])
        with self.assertRaises(BackupError):
            validate_sequences(lambda sql: 1, [['seq', None, None, 1, False, 50]])

    def test_cast_does_not_hide_changed_values(self):
        def checks(sql):
            return canonical({'constraints': [['t', 'check', True, sql]]})
        a = "(ARRAY['ABC'::character varying])::text[]"
        b = "ARRAY[('ABC'::character varying)::text]"
        self.assertEqual(checks(a), checks(b))
        self.assertNotEqual(checks(a), checks(b.replace('ABC', 'DEF')))


if __name__ == '__main__':
    unittest.main()
