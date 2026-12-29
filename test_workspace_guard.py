import tempfile
import unittest
from pathlib import Path

import workspace_guard as guard


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.project = root / 'project'
        self.project.mkdir()
        self.data = root / 'data'
        (self.project / 'main.py').write_text('old\n')
        (self.project / '.env').write_text('secret')
        self.run = guard.create_run(self.project, self.data)
        self.work = self.run / 'workspace'

    def tearDown(self):
        self.temp.cleanup()

    def test_apply_and_rollback(self):
        self.assertFalse((self.work / '.env').exists())
        (self.work / 'main.py').write_text('new\n')
        (self.work / 'extra.py').write_text('extra\n')
        self.assertEqual(guard.changes(self.run), {'extra.py': 'new', 'main.py': 'modified'})
        guard.apply_changes(self.run, ['main.py', 'extra.py'], self.project, guard.files(self.work))
        self.assertEqual((self.project / 'main.py').read_text(), 'new\n')
        guard.rollback(self.run, self.project)
        self.assertEqual((self.project / 'main.py').read_text(), 'old\n')
        self.assertFalse((self.project / 'extra.py').exists())

    def test_conflict_does_not_overwrite(self):
        (self.work / 'main.py').write_text('proposal')
        (self.project / 'main.py').write_text('external edit')
        with self.assertRaises(ValueError):
            guard.apply_changes(self.run, ['main.py'], self.project, guard.files(self.work))
        self.assertEqual((self.project / 'main.py').read_text(), 'external edit')

    def test_rollback_conflict(self):
        (self.work / 'main.py').write_text('proposal')
        guard.apply_changes(self.run, ['main.py'], self.project, guard.files(self.work))
        (self.project / 'main.py').write_text('later edit')
        with self.assertRaises(ValueError):
            guard.rollback(self.run, self.project)
        self.assertEqual((self.project / 'main.py').read_text(), 'later edit')

    def test_symlink_and_traversal(self):
        try:
            (self.project / 'link').symlink_to(self.data, target_is_directory=True)
        except OSError:
            self.skipTest('Символические ссылки недоступны')
        with self.assertRaises(ValueError):
            guard.safe_path(self.project, 'link/file')
        with self.assertRaises(ValueError):
            guard.safe_path(self.project, '../outside')


if __name__ == '__main__':
    unittest.main()
