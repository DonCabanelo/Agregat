import threading
import unittest
from pathlib import Path

from battle_mode import battle_prompt, run_battle


class BattleTests(unittest.TestCase):
    def test_turns_share_previous_replies_without_project(self):
        calls, turns = [], []

        def fake(provider, command, prompt, folder, token):
            self.assertTrue(Path(folder).is_dir())
            calls.append((provider, prompt, folder))
            return provider + ' reply'

        run_battle(
            [('Codex', ['codex']), ('Google', ['agy'])],
            'Python',
            2,
            threading.Event(),
            lambda *turn: turns.append(turn),
            fake,
        )
        self.assertEqual(
            [t[:2] for t in turns], [(1, 'Codex'), (1, 'Google'), (2, 'Codex'), (2, 'Google')]
        )
        self.assertIn('Codex reply', calls[1][1])
        self.assertFalse(calls[0][2].exists())

    def test_stop_prevents_next_request(self):
        stop = threading.Event()
        calls = []

        def fake(provider, *args):
            calls.append(provider)
            stop.set()
            return 'reply'

        run_battle(
            [('Codex', []), ('Google', [])],
            'topic',
            3,
            stop,
            lambda *args: self.fail('Unexpected turn'),
            fake,
        )
        self.assertEqual(calls, ['Codex'])

    def test_invalid_participants_and_rounds(self):
        for players, rounds in [([('A', []), ('A', [])], 1), ([('A', []), ('B', [])], 4)]:
            with self.assertRaises(ValueError):
                run_battle(players, 'topic', rounds, threading.Event(), print)

    def test_prompt_limits_context(self):
        self.assertLess(len(battle_prompt('topic', 'A', [('B', 'x' * 50000)])), 10000)


if __name__ == '__main__':
    unittest.main()
