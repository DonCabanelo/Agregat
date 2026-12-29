import unittest
from accounts_ui import login_url, PROVIDERS


class AccountUrlTests(unittest.TestCase):
    def test_only_official_login_hosts(self):
        hosts = PROVIDERS['Codex']['hosts']
        self.assertEqual(
            login_url('Open https://auth.openai.com/oauth/authorize?x=1\n', hosts).host(),
            'auth.openai.com',
        )
        self.assertIsNone(login_url('https://auth.openai.com.evil.example/login\n', hosts))

    def test_ansi_output(self):
        self.assertEqual(
            login_url(
                '\x1b[94mhttps://accounts.google.com/o/oauth2/auth\x1b[0m\n',
                PROVIDERS['Google']['hosts'],
            ).host(),
            'accounts.google.com',
        )


if __name__ == '__main__':
    unittest.main()
