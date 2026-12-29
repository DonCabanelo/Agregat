import unittest
from unittest.mock import patch
from types import SimpleNamespace
import agent_options
from accounts_ui import PROVIDERS, login_url


class KiroTests(unittest.TestCase):
    def test_command_options_do_not_modify_base(self):
        base = ['kiro-cli', 'chat', '--no-interactive']
        command = agent_options.build_command('Kiro', base, 'test-model', 2)
        self.assertEqual(command[-4:], ['--model', 'test-model', '--effort', 'high'])
        self.assertEqual(base, ['kiro-cli', 'chat', '--no-interactive'])

    @patch('agent_options.executable', return_value='kiro-cli')
    @patch('agent_options.subprocess.run')
    def test_catalog(self, run, executable):
        run.return_value = SimpleNamespace(
            stdout='{"models":[{"id":"example"},{"modelId":"other"}]}'
        )
        self.assertEqual(agent_options.model_catalog('Kiro'), ['example', 'other'])

    @patch('agent_options.executable', return_value='kiro-cli')
    @patch('agent_options.subprocess.run', side_effect=OSError())
    def test_catalog_without_cli(self, run, executable):
        self.assertEqual(agent_options.model_catalog('Kiro'), [])

    def test_login_host_validation(self):
        hosts = PROVIDERS['Kiro']['hosts']
        self.assertEqual(
            login_url('https://view.awsapps.com/start/#/device\n', hosts).host(), 'view.awsapps.com'
        )
        self.assertIsNone(login_url('https://kiro.dev.evil.example/\n', hosts))


if __name__ == '__main__':
    unittest.main()
