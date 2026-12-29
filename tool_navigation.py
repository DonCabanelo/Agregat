"""Navigation and presentation for the tools center."""

from pathlib import Path

from PySide6.QtCore import QByteArray, QSize
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


GLYPHS = {
    'Модели': '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8m-8 4h5m-5 4h3"/>',
    'Навыки': '<path d="M4 5h7a3 3 0 0 1 3 3v12a4 4 0 0 0-4-3H4Zm16 0h-3a3 3 0 0 0-3 3m0 12a4 4 0 0 1 4-3h2V5"/>',
    'Плагины': '<path d="M8 3v5m8-5v5M6 8h12v4a6 6 0 0 1-6 6v3m-6-9v-4"/>',
    'Баттл': '<path d="M4 4h12a3 3 0 0 1 3 3v5a3 3 0 0 1-3 3H9l-4 3v-4a3 3 0 0 1-2-3V7a3 3 0 0 1 1-3Z"/><path d="M10 19h6l4 3v-5m-9-8h4"/>',
    'Агенты': '<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
    'Файлы': '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
    'Консоль': '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="m7 9 3 3-3 3m6 0h4"/>',
    'История': '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l4 2"/>',
    'Параметры': '<path d="M4 7h9m4 0h3M4 17h3m4 0h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
}
DETAILS = {
    'Модели': 'Выберите модель и режим рассуждения для каждого провайдера.',
    'Навыки': 'Управляйте инструкциями, которые добавляются к запросам.',
    'Плагины': 'Просматривайте и устанавливайте расширения для CLI.',
    'Баттл': 'Устройте шуточный спор между моделями и наблюдайте за репликами.',
    'Агенты': 'Запускайте задачи, сравнивайте ответы и проверяйте изменения.',
    'Файлы': 'Просматривайте содержимое текущего проекта.',
    'Консоль': 'Выполняйте команды в рабочей папке проекта.',
    'История': 'Просматривайте последние действия в Agregat.',
    'Параметры': 'Настройте оформление, голосовой ввод и лимиты.',
}


def nav_icon(name):
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
        f'fill="none" stroke="#a8c5b7" stroke-width="1.7" stroke-linecap="round" '
        f'stroke-linejoin="round">{GLYPHS[name]}</svg>'
    )
    pixmap = QPixmap()
    pixmap.loadFromData(QByteArray(svg.encode()), 'SVG')
    return QIcon(pixmap)


class ToolNavigation(QWidget):
    """Small tab-compatible navigator for the tools pages."""

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(18)
        sidebar = QFrame()
        sidebar.setObjectName('toolsNav')
        sidebar.setFixedWidth(184)
        nav = QVBoxLayout(sidebar)
        nav.setContentsMargins(10, 15, 10, 12)
        nav.setSpacing(5)
        caption = QLabel('РАЗДЕЛЫ')
        caption.setObjectName('toolsCaption')
        nav.addWidget(caption)
        nav.addSpacing(7)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.nav_layout = nav
        self.buttons = []
        self.names = []
        nav.addStretch()
        footer = QLabel('Agregat AI')
        footer.setObjectName('toolsCaption')
        nav.addWidget(footer)
        outer.addWidget(sidebar)
        panel = QWidget()
        content = QVBoxLayout(panel)
        content.setContentsMargins(0, 4, 0, 0)
        content.setSpacing(12)
        self.title = QLabel()
        self.title.setObjectName('toolsPageTitle')
        self.detail = QLabel()
        self.detail.setObjectName('toolsDetail')
        self.detail.setWordWrap(True)
        content.addWidget(self.title)
        content.addWidget(self.detail)
        self.stack = QStackedWidget()
        content.addWidget(self.stack, 1)
        outer.addWidget(panel, 1)

    def addTab(self, widget, title):
        index = self.stack.addWidget(widget)
        self.names.append(title)
        button = QPushButton(title)
        button.setObjectName('toolNavButton')
        button.setIcon(nav_icon(title))
        button.setIconSize(QSize(19, 19))
        button.setCheckable(True)
        button.clicked.connect(lambda checked=False, i=index: self.setCurrentIndex(i))
        self.group.addButton(button, index)
        self.buttons.append(button)
        # Place buttons above the stretch and footer.
        self.nav_layout.insertWidget(index + 2, button)
        if index == 0:
            self.setCurrentIndex(0)
        return index

    def setCurrentIndex(self, index):
        if 0 <= index < len(self.names):
            self.stack.setCurrentIndex(index)
            self.buttons[index].setChecked(True)
            name = self.names[index]
            self.title.setText(name)
            self.detail.setText(DETAILS.get(name, ''))


TOOLS_STYLE = """
QDialog#toolsCenter { background: #17191e; }
QDialog#toolsCenter QLabel#toolsBrand { color: #a7e6c5; font-size: 11px; font-weight: 700; }
QDialog#toolsCenter QLabel#toolsTitle { color: #f1f2f5; font-size: 25px; font-weight: 700; }
QDialog#toolsCenter QFrame#toolsNav { background: #191e24; border: 1px solid #303943; border-radius: 14px; }
QDialog#toolsCenter QLabel#toolsCaption { color: #8995a1; font-size: 11px; font-weight: 600; padding: 3px 7px; }
QDialog#toolsCenter QPushButton#toolNavButton { background: transparent; border: 1px solid transparent;
    border-radius: 9px; padding: 10px 9px; text-align: left; color: #b3bac7; }
QDialog#toolsCenter QPushButton#toolNavButton:hover { background: #26322e; color: #e7e9ee; }
QDialog#toolsCenter QPushButton#toolNavButton:checked { background: #263c35; border-color: #3b6151; color: #c8f5df; font-weight: 600; }
QDialog#toolsCenter QLabel#toolsPageTitle { color: #f1f2f5; font-size: 21px; font-weight: 700; }
QDialog#toolsCenter QLabel#toolsDetail, QDialog#toolsCenter QLabel#toolsHint { color: #9ba9a3; font-size: 12px; }
QDialog#toolsCenter QLabel#toolsSection { color: #e1eee7; font-size: 14px; font-weight: 700; }
QDialog#toolsCenter QFrame#toolsCard { background: #20242c; border: 1px solid #34424a; border-radius: 12px; }
QDialog#toolsCenter QFrame#toolsCard QLabel, QDialog#toolsCenter QFrame#toolsCard QCheckBox { background: transparent; }
QDialog#toolsCenter QPushButton#toolsPrimary { background: #a7e6c5; border: 1px solid #a7e6c5;
    color: #15251c; font-weight: 700; text-align: center; padding: 9px 15px; }
QDialog#toolsCenter QPushButton#toolsPrimary:hover { background: #c1f3d7; }
QDialog#toolsCenter QPushButton#toolsPrimary:disabled { background: #242830; color: #747d8b; border-color: #30343d; }
QDialog#toolsCenter QTreeView { background: #20242c; border: 1px solid #383e49; border-radius: 8px; padding: 5px; }
QDialog#toolsCenter QTreeView::item { padding: 5px; }
QDialog#toolsCenter QTreeView::item:selected { background: #263c35; color: #c8f5df; }
QDialog#toolsCenter QSplitter::handle { background: #303943; width: 3px; }
"""

TOOLS_STYLE += """
QDialog#toolsCenter QLabel#toolsField { color: #b3c2ba; font-size: 12px; font-weight: 600; }
QDialog#toolsCenter QComboBox { padding-right: 28px; }
QDialog#toolsCenter QComboBox::drop-down { border: none; width: 25px; }
QDialog#toolsCenter QComboBox::down-arrow { image: url(CHEVRON_PATH); width: 12px; height: 12px; }
"""
TOOLS_STYLE = TOOLS_STYLE.replace(
    'CHEVRON_PATH', (Path(__file__).resolve().parent / 'assets' / 'tools-chevron.svg').as_posix()
)
