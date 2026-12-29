import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from accounts_ui import AccountsDialog
from options_ui import OptionsDialog
from tool_navigation import ToolNavigation


class DialogSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def test_settings_navigation_and_skill_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = QSettings(str(Path(folder) / 'settings.ini'), QSettings.Format.IniFormat)
            with patch('options_ui.model_catalog', return_value=[]):
                dialog = OptionsDialog(settings, Path(folder), lambda _: None)
                nav = dialog.findChild(ToolNavigation)
                self.assertEqual(nav.names, ['Модели', 'Навыки', 'Плагины'])
                nav.setCurrentIndex(1)
                dialog.skill_list.setCurrentRow(0)
                self.assertTrue(dialog.skill_preview.toPlainText())
                nav.setCurrentIndex(2)
                self.assertTrue(nav.buttons[2].isChecked())
                dialog.close()

    def test_accounts_without_cli(self):
        dialog = AccountsDialog(lambda _: None)
        self.assertEqual(len(dialog.cards), 3)
        self.assertTrue(all(not card.login_button.isEnabled() for card in dialog.cards))
        dialog.close()


if __name__ == '__main__':
    unittest.main()
