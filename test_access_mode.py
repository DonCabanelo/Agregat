import unittest
from access_mode import system_command, system_context


class AccessModeTests(unittest.TestCase):
    def test_cli_profiles(self):
        codex = system_command('Codex', ['codex', 'exec', '--sandbox', 'workspace-write', '-'])
        self.assertIn('--dangerously-bypass-approvals-and-sandbox', codex)
        self.assertNotIn('--sandbox', codex)
        google = system_command('Google', ['agy', '--sandbox', '--mode', 'auto', '-p'])
        self.assertIn('--dangerously-skip-permissions', google)
        self.assertNotIn('--sandbox', google)
        kiro = system_command('Kiro', ['kiro-cli', 'chat', '--trust-tools=fs_read,fs_write'])
        self.assertIn('--trust-all-tools', kiro)
        self.assertFalse(any(arg.startswith('--trust-tools=') for arg in kiro))

    def test_context_contains_desktop(self):
        self.assertIn('/desktop', system_context('/home/user', '/desktop'))


if __name__ == '__main__':
    unittest.main()
