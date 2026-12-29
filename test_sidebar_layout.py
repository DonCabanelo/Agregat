import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QSettings, QUrl
from PySide6.QtWidgets import QApplication

import app


class SidebarLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.qt.setStyleSheet(app.STYLE)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        settings = QSettings(str(Path(self.temp.name) / 'settings.ini'), QSettings.Format.IniFormat)
        self.patches = [
            patch.object(app, 'DATA', Path(self.temp.name)),
            patch.object(app, 'QSettings', return_value=settings),
            patch.object(app, 'executable', return_value=None),
            patch.object(app.agents, 'model_catalog', return_value=[]),
        ]
        for item in self.patches:
            item.start()
        self.window = app.Window()
        self.window.show()
        self.flush()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def flush(self):
        for _ in range(10):
            self.qt.processEvents()

    def test_toggle_restores_geometry_at_multiple_sizes(self):
        for width, height in [(1160, 780), (850, 580), (1000, 700)]:
            self.window.resize(width, height)
            self.flush()
            before = self.window.responsive_content.geometry().getRect()
            for _ in range(3):
                self.window.toggle_sidebar()
                self.flush()
                self.assertFalse(self.window.sidebar.isVisible())
                self.window.toggle_sidebar()
                self.flush()
                self.assertTrue(self.window.sidebar.isVisible())
                self.assertEqual(self.window.sidebar.width(), 244)
                self.assertEqual(before, self.window.responsive_content.geometry().getRect())
            self.assertEqual(
                self.window.composer_actions.isVisible(),
                self.window.responsive_content.width() < 660,
            )

    def test_message_document_does_not_load_external_resources(self):
        self.window.write('Codex', '![image](https://example.com/image.png)')
        self.flush()
        document = app.OfflineDocument()
        self.assertTrue(document.loadResource(2, QUrl('https://example.com/image.png')).isEmpty())


if __name__ == '__main__':
    unittest.main()
