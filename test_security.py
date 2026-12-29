import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import workspace_guard as guard
from process_io import collect
import sandbox


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / 'project'
        self.project.mkdir()
        (self.project / 'a.txt').write_text('original')
        self.run = guard.create_run(self.project, self.root / 'data')
        self.work = self.run / 'workspace'

    def tearDown(self):
        self.temp.cleanup()

    def test_manifest_tamper_rejected(self):
        path = self.run / 'manifest.json'
        envelope = json.loads(path.read_text())
        envelope['payload']['project'] = str(self.root)
        path.write_text(json.dumps(envelope))
        with self.assertRaises(ValueError):
            guard.manifest(self.run)

    def test_wrong_project_rejected(self):
        (self.work / 'a.txt').write_text('new')
        with self.assertRaises(ValueError):
            guard.apply_changes(self.run, ['a.txt'], self.root, guard.files(self.work))

    def test_changed_proposal_rejected(self):
        (self.work / 'a.txt').write_text('reviewed')
        snapshot = guard.files(self.work)
        (self.work / 'a.txt').write_text('changed after review')
        with self.assertRaises(ValueError):
            guard.apply_changes(self.run, ['a.txt'], self.project, snapshot)
        self.assertEqual((self.project / 'a.txt').read_text(), 'original')

    def test_secrets_and_traversal(self):
        self.assertFalse(guard.allowed('id_rsa'))
        self.assertFalse(guard.allowed('.netrc'))
        for name in ('../escape', '/absolute', '.env', 'x/../../escape'):
            with self.assertRaises(ValueError):
                guard.safe_path(self.project, name)

    def test_symlink_rejected(self):
        try:
            (self.work / 'link').symlink_to(self.project, target_is_directory=True)
        except OSError:
            self.skipTest('Symlinks unavailable')
        with self.assertRaises(ValueError):
            guard.safe_path(self.work, 'link/a.txt')

    def test_output_limit(self):
        p = subprocess.Popen(
            [sys.executable, '-c', 'import sys; sys.stdout.write("x"*1000000)'],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        with self.assertRaises(ValueError):
            collect(p, '', threading.Event(), p.kill, limit=10000)
        p.wait(timeout=5)

    def test_bounded_io(self):
        p = subprocess.Popen(
            [sys.executable, '-c', 'import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())'],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        out, err = collect(p, 'привет', threading.Event(), p.kill)
        self.assertEqual(out.strip(), 'привет')
        self.assertEqual(err, '')

    @unittest.skipUnless(
        sys.platform.startswith('linux') and sandbox.available(), 'Bubblewrap unavailable'
    )
    def test_sandbox_mounts(self):
        fake_home = self.root / 'home'
        (fake_home / '.codex').mkdir(parents=True)
        (fake_home / '.codex/auth.json').write_text('{}')
        binary = Path('/usr/bin/true')
        if not binary.exists():
            self.skipTest('true unavailable')
        with patch('sandbox.Path.home', return_value=fake_home):
            cmd = sandbox.command([str(binary)], 'Codex', self.root / 'sandbox-data', self.work)
        result = subprocess.run(cmd, capture_output=True)
        if result.returncode and b'Operation not permitted' in result.stderr:
            self.skipTest('User namespaces unavailable')
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        private = self.root / 'private.txt'
        private.write_text('private')
        script = (
            'from pathlib import Path; '
            f'assert not Path({str(private)!r}).exists(); '
            'Path("/workspace/allowed.txt").write_text("ok")'
        )
        with patch('sandbox.seed_home', return_value=fake_home):
            cmd = sandbox.command(['/usr/bin/python3', '-c', script], 'Codex', self.root, self.work)
        result = subprocess.run(cmd, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        self.assertEqual((self.work / 'allowed.txt').read_text(), 'ok')


if __name__ == '__main__':
    unittest.main()
