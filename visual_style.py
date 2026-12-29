"""Shared finishing styles for the desktop interface."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QPushButton


def polished_style(base):
    arrow = (Path(base) / 'assets' / 'tools-chevron.svg').as_posix()
    return (
        """
QPushButton, QToolButton { selection-background-color: #446653; }
QPushButton#nav { min-height: 20px; padding: 7px 10px; border-radius: 9px; }
QFrame#sidebar[compact="true"] QPushButton#nav,
QFrame#sidebar[compact="true"] QPushButton#new { min-height: 17px; padding: 4px 10px; }
QPushButton#nav:hover { background: #26322e; border: 1px solid #34463e; }
QPushButton#nav:checked, QPushButton#nav:checked:hover {
    background: #263c35; border: 1px solid #3b6151; color: #c8f5df;
}
QPushButton#new { min-height: 20px; padding: 7px 10px; border-radius: 9px; }
QPushButton#new:hover { background: #39483f; border-color: #648774; }
QLabel#section { padding-left: 3px; }
QLabel#sidebarFoot { color: #89969e; font-size: 11px; padding: 6px 3px 2px; }
QComboBox { padding: 8px 28px 8px 10px; min-height: 17px; border-radius: 9px; }
QComboBox::drop-down { subcontrol-origin: border; subcontrol-position: top right;
    width: 25px; border: none; background: transparent; }
QComboBox::down-arrow { image: url(ARROW); width: 12px; height: 12px; }
QComboBox QAbstractItemView { padding: 4px; border: 1px solid #404b46;
    background: #272b34; selection-background-color: #30483b; }
QComboBox:focus, QLineEdit:focus { border-color: #76c79f; }
QToolButton#headerAction { min-width: 20px; min-height: 20px; padding: 7px;
    border-radius: 9px; background: #242b30; border: 1px solid #35413d; }
QToolButton#headerAction:hover { background: #303d37; border-color: #4b6556; }
QToolButton#headerAction::menu-indicator { width: 0px; height: 0px; }
QLabel#statusPill { padding: 5px 10px; }
QWidget#composerActions { background: transparent; }
QFrame#composer { border: 1px solid #3b4b45; border-radius: 18px; }
QPushButton#send { min-height: 20px; padding: 8px 14px; border-radius: 10px; }
QPushButton#suggestionCard { border-radius: 14px; }
QFrame#userMessage, QFrame#modelMessage { border-radius: 14px; }
QToolTip { background: #27332e; color: #e3f4e9; border: 1px solid #456153; padding: 6px; }
""".replace('ARROW', arrow)
        + DIALOG_STYLE
    )


class ProviderButton(QPushButton):
    """A provider row with a consistently aligned CLI availability indicator."""

    def __init__(self, name, available):
        super().__init__(name)
        self.available = bool(available)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#87d8ad' if self.available else '#64717a'))
        painter.drawEllipse(self.width() - 19, (self.height() - 7) // 2, 7, 7)
        painter.end()


DIALOG_STYLE = """
QPlainTextEdit#codeView { font-family: 'Cascadia Mono', 'DejaVu Sans Mono', monospace; font-size: 12px; }
QDialog QFrame#toolsNav { background: #191e24; border: 1px solid #303943; border-radius: 14px; }
QDialog QLabel#toolsCaption { color: #8995a1; font-size: 11px; font-weight: 600; padding: 3px 7px; }
QDialog QPushButton#toolNavButton { background: transparent; border: 1px solid transparent;
    border-radius: 9px; padding: 10px 9px; text-align: left; color: #b3bac7; }
QDialog QPushButton#toolNavButton:hover { background: #26322e; color: #e7e9ee; }
QDialog QPushButton#toolNavButton:checked { background: #263c35; border-color: #3b6151; color: #c8f5df; font-weight: 600; }
QDialog QLabel#toolsPageTitle { color: #f1f2f5; font-size: 20px; font-weight: 700; }
QDialog QLabel#toolsDetail { color: #9ba9a3; font-size: 12px; }
QLabel#dialogTitle { color: #f1f2f5; font-size: 23px; font-weight: 700; }
QLabel#dialogSubtitle { color: #a4afb7; font-size: 13px; }
QFrame#dialogDivider { background: #303941; border: none; max-height: 1px; }
QFrame#dialogSection { background: #20242c; border: 1px solid #34424a; border-radius: 12px; }
QFrame#dialogSection QLabel, QFrame#accountCard QLabel { background: transparent; border: none; }
QLabel#sectionTitle { color: #e1eee7; font-size: 15px; font-weight: 700; }
QLabel#fieldLabel { color: #b3c2ba; font-size: 12px; font-weight: 600; }
QPushButton#primaryAction { background: #a7e6c5; border: 1px solid #a7e6c5;
    color: #15251c; font-weight: 700; text-align: center; padding: 8px 14px; }
QPushButton#primaryAction:hover { background: #c1f3d7; }
QPushButton#primaryAction:disabled { background: #242830; color: #747d8b; border-color: #30343d; }
QDialogButtonBox QPushButton { text-align: center; min-width: 76px; padding: 8px 12px; }
QListWidget#settingsNav { border: 1px solid #303943; border-radius: 12px; padding: 6px; }
QMenu { padding: 5px; border: 1px solid #404b46; border-radius: 9px; }
QMenu::item { padding: 8px 22px 8px 12px; border-radius: 6px; }
QMenu::item:selected { background: #30483b; color: #d5f5e2; }
QMenu::separator { height: 1px; background: #404b46; margin: 5px 8px; }
QPushButton:focus, QToolButton:focus, QListWidget:focus, QPlainTextEdit:focus,
QTextEdit:focus { border-color: #76c79f; }
QMessageBox QLabel { background: transparent; }
QMessageBox QPushButton { min-width: 70px; text-align: center; }
QSplitter::handle { background: #303943; width: 4px; height: 4px; }
QScrollArea#dialogScroll { border: none; background: transparent; }
QWidget#dialogScrollContents { background: transparent; }
QFrame#accountCard { background: #20242c; border: 1px solid #34424a; border-radius: 12px; }
"""
