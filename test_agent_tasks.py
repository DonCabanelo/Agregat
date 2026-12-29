import unittest
from unittest.mock import patch
from threading import Event
import agent_tasks


class TaskTests(unittest.TestCase):
    def test_quota_detection(self):
        self.assertTrue(agent_tasks.is_quota_error('Rate limit exceeded'))
        self.assertTrue(agent_tasks.is_quota_error('RESOURCE_EXHAUSTED'))
        self.assertFalse(agent_tasks.is_quota_error('File not found'))

    def test_read_only(self):
        cmd = agent_tasks.read_only_command(
            'Codex', ['codex', 'exec', '--sandbox', 'workspace-write', '-']
        )
        self.assertIn('read-only', cmd)
        self.assertNotIn('workspace-write', cmd)

    def test_team_with_local_fake_cli(self):
        import sys
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / 'project'
            project.mkdir()
            (project / 'main.txt').write_text('original')
            command = [
                sys.executable,
                '-c',
                'import sys; from pathlib import Path; sys.stdin.buffer.read(); '
                'Path("main.txt").write_text("proposal"); print("done")',
            ]
            run, report = agent_tasks.run_team(
                [('Codex', command, 'Разработка')], 'task', project, root / 'data', Event()
            )
            self.assertIn('done', report)
            self.assertEqual((project / 'main.txt').read_text(), 'original')
            self.assertEqual((Path(run) / 'workspace' / 'main.txt').read_text(), 'proposal')

    @patch('agent_tasks.create_workspace')
    @patch('agent_tasks.finish_run')
    @patch('agent_tasks.invoke')
    def test_fallback_uses_fresh_workspaces(self, invoke, finish, create):
        from pathlib import Path

        create.side_effect = [Path('/run1'), Path('/run2')]
        invoke.side_effect = [ValueError('quota exceeded'), 'answer']
        provider, output, error, run = agent_tasks.chat_job(
            [('Codex', ['a']), ('Google', ['b'])],
            'task',
            Path('/project'),
            Path('/data'),
            Event(),
            False,
            None,
            lambda msg: None,
        )
        self.assertEqual((provider, output, error), ('Google', 'answer', ''))
        self.assertEqual(Path(run), Path('/run2'))
        self.assertEqual(create.call_count, 2)


if __name__ == '__main__':
    unittest.main()
