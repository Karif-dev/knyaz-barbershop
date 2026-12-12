import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import isolated_fetch as fetch


@unittest.skipUnless(hasattr(os, 'posix_fadvise') and os.path.isdir('/proc/self/fd'), 'Linux cache advice')
class DriverCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.driver = self.base / 'driver'
        self.root = self.base / 'browsers'
        self.node = self.driver / 'node'
        self.bundle = self.driver / 'package/lib/coreBundle.js'
        self.chrome = self.root / 'chromium_headless_shell-123/shell'
        self.profile = self.root / 'profile/photos.db'
        for path in (self.node, self.bundle, self.chrome, self.profile):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'x' * 300000)
        (self.bundle.parent/'unsafeBundle.js').symlink_to(self.profile)
        self.calls = []

    def advise(self, fd, start, length, hint):
        self.assertEqual((start, length, hint), (0, 0, os.POSIX_FADV_DONTNEED))
        self.calls.append(Path(os.readlink('/proc/self/fd/' + str(fd))))

    def release(self, **extra):
        env = {'PLAYWRIGHT_BROWSERS_PATH': str(self.root), **extra}
        with patch.dict(os.environ, env, clear=True), patch.object(fetch, '_driver_directory', return_value=self.driver), patch.object(os, 'posix_fadvise', side_effect=self.advise):
            fetch._release_browser_file_cache()

    def test_includes_private_node_and_js_but_excludes_profiles_and_links(self):
        self.release()
        self.assertCountEqual(self.calls, [self.node, self.bundle, self.chrome])
        self.assertEqual(self.profile.read_bytes(), b'x' * 300000)

    def test_never_hints_external_node(self):
        self.release(PLAYWRIGHT_NODEJS_PATH=str(self.profile))
        self.assertCountEqual(self.calls, [self.bundle, self.chrome])

    def test_absent_browser_directory_does_not_skip_driver(self):
        self.release(PLAYWRIGHT_BROWSERS_PATH=str(self.base/'absent'))
        self.assertCountEqual(self.calls, [self.node, self.bundle])

    def test_unsupported_cache_advice_is_harmless(self):
        self.advise = OSError('unsupported')
        self.release()
