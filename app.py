import hashlib
import math
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import tempfile
from datetime import datetime
import workspace_guard as guard
from access_mode import system_command, system_context, AccessProfile
from tools_center import ToolsCenter, DiffColors, theme_sheet
from ui_components import DialogHeader, dialog_footer
from cli_paths import executable
from visual_style import polished_style, ProviderButton
import agent_tasks
import activity_log
import sandbox
from welcome_ui import WelcomePanel
import agent_options as agents
from options_ui import OptionsDialog
from accounts_ui import AccountsDialog

from PySide6.QtCore import QByteArray, QObject, Qt, Signal, QTimer, QSettings, QStandardPaths, QSize
from PySide6.QtGui import QKeySequence, QShortcut, QTextDocument, QIcon, QPixmap
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QInputDialog,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QMenu,
    QSizePolicy,
    QScrollArea,
)

BASE = Path(__file__).resolve().parent
DATA = Path.home() / '.agregat-ai'
COMMANDS = {
    'Codex': ['codex', 'exec', '--skip-git-repo-check', '--sandbox', 'workspace-write', '-'],
    'Google': ['agy', '--no-server', '--sandbox', '--mode', 'auto', '-p'],
    'Kiro': [
        'kiro-cli',
        'chat',
        '--v3',
        '--no-interactive',
        '--workspace-trust',
        'untrusted',
        '--trust-tools=fs_read,fs_write',
        '--wrap',
        'never',
    ],
}
COLORS = {
    'Codex': '#53d6b4',
    'Claude': '#f1ab82',
    'Google': '#96a9ff',
    'Gemini': '#96a9ff',
    'Kimi': '#89baff',
    'Kiro': '#d3a2ff',
}


def history_path(project):
    return DATA / (hashlib.sha256(str(project).encode()).hexdigest() + '.json')


def validate_history(value):
    if not isinstance(value, list) or any(
        not isinstance(entry, dict)
        or not isinstance(entry.get('role'), str)
        or not isinstance(entry.get('text'), str)
        for entry in value
    ):
        raise ValueError('Неверный формат истории диалога.')
    return value


def load_history(project):
    path = history_path(project)
    if not path.exists():
        return []
    with path.open('rb') as stream:
        data = stream.read(32 * 1024 * 1024 + 1)
    if len(data) > 32 * 1024 * 1024:
        raise ValueError('История диалога слишком большая.')
    return validate_history(json.loads(data))


def save_history(project, history):
    validate_history(history)
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = history_path(project)
    fd, temporary = tempfile.mkstemp(dir=DATA)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(history, stream, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def make_prompt(history, question):
    recent = json.dumps(history[-8:], ensure_ascii=False)[-16000:]
    return (
        f'Ты работаешь с проектом в текущей папке. Обращайся к файлам только при необходимости для задачи. '
        f'На обычные вопросы отвечай прямо, без запуска команд.\n'
        f'История агрегатора (может быть обрезана):\n{recent}\nНовая задача:\n{question}'
    )


class Events(QObject):
    finished = Signal(str, str, str, str)
    review = Signal(str)
    notice = Signal(str)


class ReviewDialog(QDialog):
    def __init__(self, run, project, parent=None):
        super().__init__(parent)
        self.run = run
        self.project = project
        guard.bound_manifest(run, project)
        self.reviewed = guard.files(run / 'workspace')
        self.setWindowTitle('Проверка изменений')
        self.resize(920, 600)
        self.setMinimumSize(660, 440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(14)
        layout.addWidget(
            DialogHeader(
                'Проверка изменений',
                'Выберите файлы для переноса в проект. Удаления не применяются.',
            )
        )
        split = QSplitter()
        files = QWidget()
        fl = QVBoxLayout(files)
        fl.setContentsMargins(0, 0, 6, 0)
        files_title = QLabel('Файлы')
        files_title.setObjectName('sectionTitle')
        fl.addWidget(files_title)
        self.list = QListWidget()
        fl.addWidget(self.list)
        preview = QWidget()
        pl = QVBoxLayout(preview)
        pl.setContentsMargins(6, 0, 0, 0)
        self.diff_title = QLabel('Различия')
        self.diff_title.setObjectName('sectionTitle')
        self.diff_title.setTextFormat(Qt.TextFormat.PlainText)
        pl.addWidget(self.diff_title)
        self.diff = QPlainTextEdit()
        self.diff.setObjectName('codeView')
        self.diff_highlighter = DiffColors(self.diff.document())
        self.diff.setReadOnly(True)
        self.diff.setPlaceholderText('Выберите файл для просмотра изменений.')
        pl.addWidget(self.diff)
        split.addWidget(files)
        split.addWidget(preview)
        split.setSizes([270, 580])
        layout.addWidget(split, 1)
        for name, kind in guard.changes(run).items():
            item = QListWidgetItem(
                f'{ {"new": "+", "modified": "~", "deleted": "−"}[kind] }  {name}'
            )
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Unchecked if kind == 'deleted' else Qt.CheckState.Checked
            )
            if kind == 'deleted':
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self.list.addItem(item)
        self.list.currentItemChanged.connect(self.show_diff)
        if self.list.count():
            self.list.setCurrentRow(0)
        buttons = QDialogButtonBox()
        apply = buttons.addButton('Применить выбранное', QDialogButtonBox.ButtonRole.AcceptRole)
        apply.setObjectName('primaryAction')
        self.apply_button = apply
        self.list.itemChanged.connect(self.update_selection)
        self.update_selection()
        discard = buttons.addButton('Отклонить правки', QDialogButtonBox.ButtonRole.DestructiveRole)
        later = buttons.addButton('Позже', QDialogButtonBox.ButtonRole.RejectRole)
        apply.clicked.connect(self.apply)
        discard.clicked.connect(self.discard)
        later.clicked.connect(self.reject)
        dialog_footer(layout, buttons)

    def update_selection(self, *_):
        self.apply_button.setEnabled(
            any(
                self.list.item(i).checkState() == Qt.CheckState.Checked
                for i in range(self.list.count())
            )
        )

    def show_diff(self, item, previous=None):
        if item:
            self.diff_title.setText('Различия · ' + item.data(Qt.ItemDataRole.UserRole))
            try:
                self.diff.setPlainText(
                    guard.diff_text(
                        self.run, item.data(Qt.ItemDataRole.UserRole), self.project, self.reviewed
                    )
                    or 'Текстовых различий нет.'
                )
            except (OSError, ValueError) as error:
                self.diff.setPlainText(str(error))

    def apply(self):
        names = [
            self.list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.list.count())
            if self.list.item(i).checkState() == Qt.CheckState.Checked
        ]
        if not names:
            return
        try:
            activity_log.record(DATA, 'apply_changes', outcome='requested')
            guard.apply_changes(self.run, names, self.project, self.reviewed)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'Изменения не применены', str(error))
            return
        self.accept()

    def discard(self):
        if (
            QMessageBox.question(
                self, 'Отклонить правки', 'Отклонить предложение? Копия останется на диске.'
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            guard.mark_state(self.run, 'discarded')
        except OSError as error:
            QMessageBox.warning(self, 'Правки', str(error))
            return
        self.reject()


ICONS = {
    'panel': '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>',
    'settings': '<path d="M4 7h9m4 0h3M4 17h4m4 0h8"/><circle cx="15" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
    'undo': '<path d="M9 6 3 12l6 6M3 12h11a6 6 0 0 1 6 6"/>',
    'layers': '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/>',
    'folder': '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
    'plus': '<path d="M12 5v14M5 12h14"/>',
    'chat': '<path d="M20 11a8 8 0 0 1-8 8H5l1-4a8 8 0 1 1 14-4Z"/>',
    'shield': '<path d="m12 3 8 3v6c0 5-4 8-8 10-4-2-8-5-8-10V6l8-3Z"/><path d="m9 12 2 2 4-4"/>',
    'arrow': '<path d="M12 19V5m-6 6 6-6 6 6"/>',
    'code': '<path d="m8 7-5 5 5 5m8-10 5 5-5 5m-3-13-2 16"/>',
    'spark': '<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3Z"/>',
    'more': '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    'mic': '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3m-4 0h8"/>',
    'copy': '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
}


def icon(name, color='#aeb5c2'):
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" '
        f'stroke-linejoin="round">{ICONS[name]}</svg>'
    )
    pixmap = QPixmap()
    pixmap.loadFromData(QByteArray(svg.encode()), 'SVG')
    return QIcon(pixmap)


STYLE = """
QWidget { background: #17191e; color: #e7e9ee; font-family: 'Inter', 'DejaVu Sans'; font-size: 13px; }
QLabel { background: transparent; }
QFrame#sidebar { background: #1e2128; border-right: 1px solid #30343e; }
QFrame#sidebar QLabel, QFrame#sidebar QCheckBox { background: transparent; }
QLabel#brand { font-size: 21px; font-weight: 700; color: #f5f6f8; }
QLabel#muted { color: #929aa9; font-size: 12px; }
QLabel#section { color: #858e9e; font-size: 11px; font-weight: 600; }
QLabel#heading { font-size: 18px; font-weight: 700; color: #f1f2f5; }
QLabel#guard { color: #9ad8bd; font-size: 12px; }
QLabel#hero { font-size: 29px; font-weight: 700; color: #f1f2f5; }
QPushButton, QToolButton { background: #272b34; border: 1px solid #383d48; border-radius: 9px; padding: 9px 12px; text-align: left; }
QPushButton:hover, QToolButton:hover { background: #333842; }
QPushButton:pressed, QToolButton:pressed { background: #3c424e; }
QPushButton#nav { background: transparent; border: 1px solid transparent; padding: 9px 10px; }
QPushButton#nav:hover { background: #2b303a; }
QPushButton#nav:checked { background: #303943; border: 1px solid #404d59; color: #d7f5e5; }
QPushButton#new { background: #303a36; border: 1px solid #455b50; color: #c5f3db; font-weight: 600; }
QPushButton#send { background: #a7e6c5; color: #15251c; border: 0; font-weight: 700; text-align: center; padding: 9px 15px; }
QPushButton#send:hover { background: #c1f3d7; }
QPushButton:disabled { color: #747d8b; background: #242830; border-color: #30343d; }
QFrame#composer { background: #23262e; border: 1px solid #3c414c; border-radius: 17px; }
QTextEdit#input { background: transparent; border: none; padding: 4px; selection-background-color: #446653; }
QTextBrowser#chatlog { background: #17191e; border: none; padding: 5px; selection-background-color: #446653; }
QTextBrowser, QPlainTextEdit { background: #20242c; border: 1px solid #383e49; border-radius: 8px; padding: 8px; }
QComboBox { background: #282c35; border: 1px solid #383d48; border-radius: 8px; padding: 8px; }
QComboBox QAbstractItemView, QMenu { background: #272b34; color: #e7e9ee; selection-background-color: #39464a; }
QPushButton#tool { background: transparent; border: 1px solid transparent; padding: 7px 9px; color: #b3bac7; }
QPushButton#tool:hover { background: #30343e; color: #ffffff; }
QPushButton#stop { color: #ffb4a9; }
QCheckBox { background: transparent; color: #b3bac7; spacing: 8px; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #505867; border-radius: 4px; background: #282c35; }
QCheckBox::indicator:checked { background: #a7e6c5; border: 1px solid #a7e6c5; }
QListWidget { background: #20242c; border: 1px solid #383e49; border-radius: 8px; }
QListWidget::item { padding: 6px; }
QListWidget::item:selected { background: #34483e; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
QScrollBar::handle:vertical { background: #404651; min-height: 28px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QPushButton#suggestion { background: #20242b; border: 1px solid #363c46; padding: 12px; border-radius: 12px; }
QPushButton#suggestion:hover { background: #2b3435; border-color: #527568; }
QCheckBox::indicator:checked { image: url(CHECK_ICON_PATH); }
QFrame#divider { background: #30343e; max-height: 1px; }
QListWidget#settingsNav { background: #1e2128; border: 1px solid #303640; border-radius: 12px; padding: 6px; }
QListWidget#settingsNav::item { padding: 11px 8px; border-radius: 7px; }
QListWidget#settingsNav::item:selected { background: #34453c; color: #c5f3db; }
QLineEdit { background: #282c35; border: 1px solid #383d48; border-radius: 8px; padding: 9px; }
QFrame#accountCard { background: #20242c; border: 1px solid #363c46; border-radius: 14px; }
QFrame#accountCard QLabel { background: transparent; border: none; }
QScrollArea#chatScroll, QScrollArea#welcomeScroll, QWidget#chatContents { background: #17191e; border: none; }
QFrame#userMessage { background: #26352e; border: 1px solid #34483c; border-radius: 14px; }
QFrame#modelMessage { background: #20242c; border: 1px solid #303640; border-radius: 14px; }
QFrame#userMessage QLabel, QFrame#modelMessage QLabel { background: transparent; }
QTextBrowser#messageBody { background: transparent; border: none; padding: 0; selection-background-color: #446653; }
QToolButton#copyMessage { background: transparent; border: none; padding: 4px; }
QToolButton#copyMessage:hover { background: #39423e; }
"""
STYLE += """
QFrame#sidebar { background: #191e24; border-right: 1px solid #303941; }
QLabel#brand { font-size: 22px; font-weight: 700; color: #eef6f2; }
QLabel#section { color: #84929c; font-size: 11px; font-weight: 700; }
QPushButton#nav:checked { background: #263c35; border: 1px solid #3b6151; color: #c8f5df; }
QPushButton#nav:hover { background: #26322e; }
QLabel#statusPill { color: #a6dbbe; background: #21352b; border: 1px solid #304b3b;
                    border-radius: 10px; padding: 4px 10px; font-size: 11px; }
QFrame#welcomeHero { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #22382f, stop:0.55 #202b2b, stop:1 #20242c);
                    border: 1px solid #385347; border-radius: 20px; }
QFrame#welcomeHero QLabel { background: transparent; border: none; }
QLabel#eyebrow { color: #90dcb4; font-size: 11px; font-weight: 700; }
QLabel#hero { font-size: 32px; color: #f1f7f3; }
QLabel#heroDetail { color: #b3c8bd; font-size: 14px; }
QPushButton#suggestionCard { background: #20272d; border: 1px solid #34424a;
                            border-radius: 14px; text-align: left; padding: 0; }
QPushButton#suggestionCard:hover { background: #27362f; border-color: #58836c; }
QPushButton#suggestionCard QLabel { background: transparent; border: none; }
QLabel#cardTitle { color: #e1eee7; font-size: 14px; font-weight: 700; }
QLabel#cardDetail { color: #9ba9a3; font-size: 12px; }
QFrame#composer { background: #20272c; border: 1px solid #3b4b45; border-radius: 18px; }
QComboBox:focus, QPushButton:focus, QTextEdit:focus { border-color: #76c79f; }
"""
STYLE += """
QScrollArea#sidebarScroll { border: none; background: #191e24; }
QTabWidget::pane { border: 1px solid #35413d; border-radius: 12px; background: #1b2125; }
QTabBar::tab { background: #222a30; color: #b3c2ba; padding: 9px 14px;
               border: 1px solid #35413d; border-radius: 8px; margin: 2px; }
QTabBar::tab:selected { background: #30483b; color: #d5f5e2; border-color: #50755d; }
QTabBar::tab:hover { background: #29372f; }
QToolButton { padding: 7px; }
"""
STYLE = STYLE.replace('CHECK_ICON_PATH', str(BASE / 'assets' / 'check.svg'))
STYLE += polished_style(BASE)


class OfflineDocument(QTextDocument):
    def loadResource(self, resource_type, url):
        # Model Markdown must never load external or local images automatically.
        return QByteArray()


class MessageBody(QTextBrowser):
    def __init__(self, role, content, parent=None):
        super().__init__(parent)
        self.setDocument(OfflineDocument(self))
        self.setObjectName('messageBody')
        self.setOpenLinks(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(2)
        self.document().setDefaultStyleSheet(
            'p { margin-top: 5px; margin-bottom: 8px; } '
            'pre { background-color: #14161b; color: #c5e7da; } '
            'code, a { color: #a7e6c5; }'
        )
        if role in COLORS:
            self.setMarkdown(content)
        else:
            self.setPlainText(content)
        self.document().documentLayout().documentSizeChanged.connect(self.fit_height)
        self.fit_height(self.document().size())

    def fit_height(self, size):
        height = max(24, math.ceil(size.height()) + 4)
        if self.height() != height:
            self.setFixedHeight(height)


class ChatView(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setObjectName('chatScroll')
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.contents = QWidget()
        self.contents.setObjectName('chatContents')
        self.rows = QVBoxLayout(self.contents)
        self.rows.setContentsMargins(2, 8, 8, 8)
        self.rows.setSpacing(12)
        self.rows.addStretch()
        self.setWidget(self.contents)

    def clear(self):
        while self.rows.count() > 1:
            item = self.rows.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

    def add_message(self, role, content):
        card = QFrame()
        card.setObjectName('userMessage' if role == 'Ты' else 'modelMessage')
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(6)
        header = QHBoxLayout()
        author = QLabel(role)
        author.setStyleSheet(f'color: {COLORS.get(role, "#b3bac7")}; font-weight: 700;')
        header.addWidget(author)
        header.addStretch()
        copy = QToolButton()
        copy.setObjectName('copyMessage')
        copy.setIcon(icon('copy'))
        copy.setToolTip('Копировать сообщение')
        copy.clicked.connect(lambda: QApplication.clipboard().setText(content))
        header.addWidget(copy)
        layout.addLayout(header)
        layout.addWidget(MessageBody(role, content))
        self.rows.insertWidget(self.rows.count() - 1, card)
        QTimer.singleShot(0, self.scroll_bottom)

    def scroll_bottom(self):
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())


class ComposerInput(QTextEdit):
    send_requested = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(54)
        self.setMaximumHeight(160)
        self.document().documentLayout().documentSizeChanged.connect(self.fit_height)

    def fit_height(self, size):
        self.setFixedHeight(max(54, min(160, math.ceil(size.height()) + 12)))

    def keyPressEvent(self, event):
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            self.send_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Agregat AI')
        self.resize(1160, 780)
        self.setMinimumSize(850, 580)
        self.project = None
        self.history = []
        self.settings = QSettings('Agregat', 'AgregatAI')
        self.model = 'Codex'
        self.busy = False
        self.system_access_confirmed = False
        self.process = None
        self.cancelled = threading.Event()
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.update_elapsed)
        self.events = Events()
        self.events.finished.connect(self.finished)
        self.events.review.connect(self.review_run)
        self.events.notice.connect(self.status_notice)
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName('sidebar')
        side = QVBoxLayout(sidebar)
        self.sidebar_body = sidebar
        self.sidebar_layout = side
        self.sidebar_dense = False
        sidebar.setProperty('compact', False)
        side.setContentsMargins(14, 20, 14, 16)
        side.setSpacing(6)
        brand = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(
            QPixmap(str(BASE / 'assets' / 'agregat-ai.svg')).scaled(
                32,
                32,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        brand.addWidget(mark)
        brand.addWidget(self.label('Agregat', 'brand'))
        brand.addStretch()
        side.addLayout(brand)
        side.addSpacing(18)
        self.new_button = QPushButton('Новый диалог')
        self.new_button.setObjectName('new')
        self.new_button.setIcon(icon('plus', '#c5f3db'))
        self.new_button.clicked.connect(self.new_chat)
        side.addWidget(self.new_button)
        side.addSpacing(16)
        side.addWidget(self.label('ПРОЕКТ', 'section'))
        self.folder_button = QPushButton('Открыть папку')
        self.folder_button.setObjectName('nav')
        self.folder_button.setIcon(icon('folder'))
        self.folder_button.clicked.connect(self.choose)
        side.addWidget(self.folder_button)
        self.folder_label = self.label('Папка не выбрана', 'muted')
        self.folder_label.setWordWrap(True)
        side.addWidget(self.folder_label)
        self.recent = QComboBox()
        self.refresh_recent()
        self.recent.activated.connect(self.open_recent)
        side.addWidget(self.recent)
        side.addSpacing(18)
        side.addWidget(self.label('ПРОВАЙДЕРЫ', 'section'))
        self.buttons = {}
        for name in COMMANDS:
            available = bool(executable(COMMANDS[name][0]))
            button = ProviderButton(name, available)
            button.setObjectName('nav')
            glyph, tint = {
                'Codex': ('code', '#65d5b0'),
                'Google': ('spark', '#a2aaff'),
                'Kiro': ('layers', '#d2a4f7'),
            }[name]
            button.setIcon(icon(glyph, tint))
            button.setIconSize(QSize(19, 19))
            button.setCheckable(True)
            cli_name = 'Google Antigravity CLI' if name == 'Google' else f'{name} CLI'
            button.setToolTip(cli_name + (' · установлен' if available else ' · не найден'))
            button.clicked.connect(lambda checked=False, n=name: self.select(n))
            side.addWidget(button)
            self.buttons[name] = button
        saved_model = self.settings.value('model', 'Codex')
        self.select(saved_model if saved_model in COMMANDS else 'Codex')
        side.addSpacing(16)
        side.addWidget(self.label('ИЗМЕНЕНИЯ', 'section'))
        self.pending_button = QPushButton('Проверить правки')
        self.pending_button.setObjectName('nav')
        self.pending_button.setIcon(icon('shield'))
        self.pending_button.clicked.connect(self.pending_review)
        side.addWidget(self.pending_button)
        self.rollback_button = QPushButton('Откатить правки')
        self.rollback_button.setObjectName('nav')
        self.rollback_button.setIcon(icon('undo'))
        self.rollback_button.clicked.connect(self.rollback_review)
        side.addWidget(self.rollback_button)
        side.addStretch()
        self.accounts_button = QPushButton('Аккаунты')
        self.accounts_button.setObjectName('nav')
        self.accounts_button.setIcon(icon('shield'))
        self.accounts_button.clicked.connect(self.open_accounts)
        side.addWidget(self.accounts_button)
        self.options_button = QPushButton('Настройки')
        self.options_button.setObjectName('nav')
        self.options_button.setIcon(icon('settings'))
        self.options_button.clicked.connect(self.open_options)
        side.addWidget(self.options_button)
        self.tools_button = QPushButton('Инструменты')
        self.tools_button.setObjectName('nav')
        self.tools_button.setIcon(icon('layers'))
        self.tools_button.clicked.connect(self.open_tools)
        side.addWidget(self.tools_button)
        self.sidebar_foot = self.label('Локальное пространство', 'sidebarFoot')
        side.addWidget(self.sidebar_foot)
        for button in sidebar.findChildren(QPushButton):
            if not button.icon().isNull():
                button.setIconSize(QSize(19, 19))
        self.sidebar_spacers = [
            (side.itemAt(i).spacerItem(), side.itemAt(i).sizeHint().height())
            for i in range(side.count())
            if side.itemAt(i).spacerItem() and not side.itemAt(i).spacerItem().expandingDirections()
        ]
        sidebar.setMinimumHeight(side.sizeHint().height())
        self.sidebar = QScrollArea()
        self.sidebar.setObjectName('sidebarScroll')
        self.sidebar.setWidgetResizable(True)
        self.sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sidebar.setFrameShape(QFrame.Shape.NoFrame)
        self.sidebar.setFixedWidth(244)
        self.sidebar_expanded = True
        self.sidebar.setWidget(sidebar)
        layout.addWidget(self.sidebar)
        main = QVBoxLayout()
        main.setContentsMargins(26, 16, 26, 18)
        main.setSpacing(12)
        header = QHBoxLayout()
        toggle = QToolButton()
        toggle.setObjectName('headerAction')
        toggle.setIcon(icon('panel'))
        toggle.setToolTip('Показать или скрыть панель  ·  Ctrl+B')
        toggle.clicked.connect(self.toggle_sidebar)
        header.addWidget(toggle)
        self.heading = self.label(f'Диалог · {self.model}', 'heading')
        header.addWidget(self.heading)
        self.status = self.label('Готов к работе', 'statusPill')
        header.addWidget(self.status)
        header.addStretch()
        self.profile = QComboBox()
        self.profile.addItems(agents.PROFILES)
        self.profile.setCurrentIndex(self.settings.value('profile/' + self.model, 0, type=int))
        self.profile.setToolTip('Режим рассуждения выбранной модели')
        self.profile.currentIndexChanged.connect(self.change_profile)
        header.addWidget(self.profile)
        menu_button = QToolButton()
        menu_button.setObjectName('headerAction')
        menu_button.setIcon(icon('more'))
        menu_button.setToolTip('Действия с диалогом')
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(menu_button)
        menu.addAction('Инструменты', self.open_tools)
        menu.addAction('Архив диалогов', self.restore_chat)
        menu.addAction('Копировать последний ответ', self.copy_answer)
        menu.addAction('Экспорт в Markdown', self.export_chat)
        menu_button.setMenu(menu)
        header.addWidget(menu_button)
        main.addLayout(header)
        divider = QFrame()
        divider.setObjectName('divider')
        main.addWidget(divider)
        content = QWidget()
        content.setMaximumWidth(850)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(12)
        self.pages = QStackedWidget()
        welcome = WelcomePanel(icon, self.suggest)
        welcome_scroll = QScrollArea()
        welcome_scroll.setObjectName('welcomeScroll')
        welcome_scroll.setFrameShape(QFrame.Shape.NoFrame)
        welcome_scroll.setWidgetResizable(True)
        welcome_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        welcome_scroll.setWidget(welcome)
        self.pages.addWidget(welcome_scroll)
        self.log = ChatView()
        self.pages.addWidget(self.log)
        content_layout.addWidget(self.pages, 1)
        self.welcome()
        composer = QFrame()
        composer.setObjectName('composer')
        compose_layout = QVBoxLayout(composer)
        compose_layout.setContentsMargins(14, 12, 14, 10)
        self.input = ComposerInput()
        self.input.setObjectName('input')
        self.input.setPlaceholderText('Опиши задачу для модели…')
        self.input.setFixedHeight(54)
        self.input.send_requested.connect(self.submit)
        compose_layout.addWidget(self.input)
        bottom = QHBoxLayout()
        self.model_picker = QComboBox()
        self.model_picker.setMaximumWidth(190)
        self.model_picker.setToolTip('Модель для текущего провайдера')
        self.refresh_model_picker()
        self.model_picker.currentIndexChanged.connect(self.pick_model)
        bottom.addWidget(self.model_picker)
        self.context_box = QCheckBox('История')
        self.context_box.setChecked(self.settings.value('share_history', True, type=bool))
        self.context_box.toggled.connect(
            lambda value: self.settings.setValue('share_history', value)
        )
        self.context_box.setToolTip('Передавать модели до 8 последних сообщений')
        bottom.addWidget(self.context_box)
        self.system_access = AccessProfile()
        self.system_access.setChecked(True)
        self.system_access.setToolTip('Разрешить CLI действия вне рабочей копии')
        bottom.addWidget(self.system_access)
        self.voice_button = QToolButton()
        self.voice_button.setIcon(icon('mic'))
        self.voice_button.setToolTip('Голосовой ввод')
        self.voice_button.clicked.connect(self.open_voice)
        bottom.addWidget(self.voice_button)
        bottom.addStretch()
        self.composer_row = bottom
        self.composer_actions = QWidget()
        self.composer_actions.setObjectName('composerActions')
        self.composer_action_row = QHBoxLayout(self.composer_actions)
        self.composer_action_row.setContentsMargins(0, 0, 0, 0)
        self.composer_action_row.addStretch()
        self.stop_button = QPushButton('Остановить')
        self.stop_button.setObjectName('stop')
        self.stop_button.setEnabled(False)
        self.stop_button.hide()
        self.stop_button.clicked.connect(self.stop)
        bottom.addWidget(self.stop_button)
        self.send = QPushButton('Отправить')
        self.send.setIcon(icon('arrow', '#15251c'))
        self.send.setObjectName('send')
        self.send.clicked.connect(self.submit)
        bottom.addWidget(self.send)
        compose_layout.addLayout(bottom)
        compose_layout.addWidget(self.composer_actions)
        self.composer_actions.hide()
        content_layout.addWidget(composer)
        hint = self.label('Enter  ·  отправить     ·     Shift + Enter  ·  новая строка', 'muted')
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(hint)
        center = QHBoxLayout()
        center.addStretch()
        self.responsive_content = content
        self.responsive_timer = QTimer(self)
        self.responsive_timer.setSingleShot(True)
        self.responsive_timer.timeout.connect(self.update_responsive_layout)
        content.installEventFilter(self)
        center.addWidget(content, 1)
        center.addStretch()
        main.addLayout(center, 1)
        layout.addLayout(main, 1)
        self.shortcut = QShortcut(QKeySequence('Ctrl+Return'), self)
        self.shortcut.activated.connect(self.submit)
        self.open_shortcut = QShortcut(QKeySequence('Ctrl+O'), self)
        self.open_shortcut.activated.connect(self.choose)
        self.sidebar_shortcut = QShortcut(QKeySequence('Ctrl+B'), self)
        self.sidebar_shortcut.activated.connect(self.toggle_sidebar)
        last = self.settings.value('last_project', '')
        if last and Path(last).is_dir():
            self.open_project(Path(last))

    @staticmethod
    def tool_button(text, callback, layout):
        button = QPushButton(text)
        button.setObjectName('tool')
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def recent_paths(self):
        value = self.settings.value('recent_projects', [])
        return [value] if isinstance(value, str) else list(value)

    def refresh_recent(self):
        self.recent.clear()
        self.recent.addItem('Выбрать из списка…', '')
        for path in self.recent_paths():
            if Path(path).is_dir():
                self.recent.addItem(f'{Path(path).name}  ·  {path}', path)
        self.recent.setCurrentIndex(0)

    def open_recent(self, index):
        path = self.recent.itemData(index)
        if path and not self.busy:
            self.open_project(Path(path))
        self.recent.setCurrentIndex(0)

    @staticmethod
    def label(text, style):
        label = QLabel(text)
        label.setObjectName(style)
        return label

    def welcome(self):
        self.log.clear()
        self.pages.setCurrentIndex(0)

    def suggest(self, prompt):
        self.input.setPlainText(prompt)
        self.input.setFocus()

    def eventFilter(self, watched, event):
        if (
            watched is getattr(self, 'responsive_content', None)
            and event.type() == QEvent.Type.Resize
        ):
            self.responsive_timer.start(0)
        return super().eventFilter(watched, event)

    def update_responsive_layout(self):
        dense = self.height() < 680
        if self.sidebar_dense != dense:
            self.sidebar_dense = dense
            self.sidebar_body.setMinimumHeight(0)
            self.sidebar_body.setProperty('compact', dense)
            for button in self.sidebar_body.findChildren(QPushButton):
                button.style().unpolish(button)
                button.style().polish(button)
            self.sidebar_foot.setVisible(not dense)
            for spacer, height in self.sidebar_spacers:
                spacer.changeSize(
                    0,
                    max(3, height // 3) if dense else height,
                    QSizePolicy.Policy.Minimum,
                    QSizePolicy.Policy.Fixed,
                )
            self.sidebar_layout.setSpacing(3 if dense else 6)
            self.sidebar_layout.setContentsMargins(14, 12 if dense else 20, 14, 10 if dense else 16)
            self.sidebar_layout.invalidate()
            self.sidebar_layout.activate()
            self.sidebar_body.setMinimumHeight(self.sidebar_layout.sizeHint().height())
        width = self.responsive_content.width()
        compact = width < 660
        self.status.setVisible(width >= 760)
        if getattr(self, 'composer_compact', False) == compact:
            return
        self.composer_compact = compact
        for button in (self.stop_button, self.send):
            self.composer_row.removeWidget(button)
            self.composer_action_row.removeWidget(button)
            (self.composer_action_row if compact else self.composer_row).addWidget(button)
        self.composer_actions.setVisible(compact)

    def toggle_sidebar(self):
        self.sidebar_expanded = not self.sidebar_expanded
        self.sidebar.setVisible(self.sidebar_expanded)
        self.responsive_timer.start(0)

    def select(self, name):
        if self.busy:
            return
        self.model = name
        self.settings.setValue('model', name)
        if hasattr(self, 'profile'):
            self.profile.blockSignals(True)
            self.profile.setCurrentIndex(self.settings.value('profile/' + name, 0, type=int))
            self.profile.blockSignals(False)
        if hasattr(self, 'model_picker'):
            self.refresh_model_picker()
        for n, button in self.buttons.items():
            button.setChecked(n == name)
        if hasattr(self, 'heading'):
            self.heading.setText(f'Диалог · {name}')

    def choose(self):
        if self.busy:
            return
        folder = QFileDialog.getExistingDirectory(self, 'Выбрать проект')
        if not folder:
            return
        self.open_project(Path(folder))

    def change_profile(self, index):
        self.settings.setValue('profile/' + self.model, index)

    def refresh_model_picker(self):
        picker = self.model_picker
        picker.blockSignals(True)
        picker.clear()
        picker.addItem('По умолчанию', '')
        catalog = agents.model_catalog(self.model)
        saved = self.settings.value('model_id/' + self.model, '')
        if saved and saved not in catalog:
            catalog.append(saved)
        for model in catalog:
            picker.addItem(model, model)
        picker.setCurrentIndex(max(0, picker.findData(saved)))
        picker.blockSignals(False)

    def pick_model(self, index):
        self.settings.setValue('model_id/' + self.model, self.model_picker.itemData(index) or '')

    def open_accounts(self):
        AccountsDialog(executable, self).exec()
        self.refresh_model_picker()

    def status_notice(self, text):
        self.status.setText(text)

    def tool_isolation(self):
        return sandbox.available()

    def open_tools(self):
        if self.busy:
            return
        base = STYLE + (globals().get('WINDOWS_STYLE', '') if os.name == 'nt' else '')
        ToolsCenter(self, DATA, list(COMMANDS), executable, COMMANDS, self.settings, base).exec()

    def open_voice(self):
        if self.busy:
            return
        base = STYLE + (globals().get('WINDOWS_STYLE', '') if os.name == 'nt' else '')
        dialog = ToolsCenter(self, DATA, list(COMMANDS), executable, COMMANDS, self.settings, base)
        dialog.quick_voice = True
        dialog.tabs.setCurrentIndex(4)
        QTimer.singleShot(0, dialog.voice_toggle)
        dialog.exec()

    def open_options(self):
        if not self.busy:
            OptionsDialog(self.settings, DATA, executable, self).exec()
            self.profile.blockSignals(True)
            self.profile.setCurrentIndex(self.settings.value('profile/' + self.model, 0, type=int))
            self.profile.blockSignals(False)
            self.refresh_model_picker()

    def open_project(self, folder):
        if self.busy:
            return
        project = folder.resolve()
        try:
            history = load_history(project)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'История', str(error))
            return
        self.project, self.history = project, history
        paths = [str(project), *[p for p in self.recent_paths() if p != str(project)]]
        self.settings.setValue('recent_projects', paths[:10])
        self.settings.setValue('last_project', str(project))
        self.refresh_recent()
        self.folder_label.setText(str(project))
        self.redraw()

    def write(self, role, content):
        self.pages.setCurrentWidget(self.log)
        self.log.add_message(role, content)

    def archive_current(self):
        if not self.project or not self.history:
            return
        DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        archive = history_path(self.project).with_suffix(f'.{stamp}.archive.json')
        archive.write_text(json.dumps(self.history, ensure_ascii=False, indent=2), encoding='utf-8')

    def redraw(self):
        self.log.clear()
        if not self.history:
            self.welcome()
        for entry in self.history:
            self.write(entry['role'], entry['text'])

    def new_chat(self):
        if self.busy or not self.project:
            return
        try:
            self.archive_current()
            save_history(self.project, [])
        except OSError as error:
            QMessageBox.warning(self, 'История', str(error))
            return
        self.history = []
        self.redraw()
        self.status.setText('Новый диалог')

    def restore_chat(self):
        if self.busy or not self.project:
            return
        prefix = history_path(self.project).stem
        archives = sorted(DATA.glob(f'{prefix}.*.archive.json'), reverse=True)
        if not archives:
            QMessageBox.information(self, 'Архив', 'Для этого проекта архивов пока нет.')
            return
        labels = [f'{p.name.split(".")[1]}  ·  {i + 1}' for i, p in enumerate(archives)]
        choice, ok = QInputDialog.getItem(self, 'Архив', 'Выбери диалог', labels, 0, False)
        if not ok:
            return
        try:
            restored = validate_history(
                json.loads(archives[labels.index(choice)].read_text(encoding='utf-8'))
            )
            self.archive_current()
            save_history(self.project, restored)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'Архив', str(error))
            return
        self.history = restored
        self.redraw()
        self.status.setText('Диалог восстановлен')

    def copy_answer(self):
        for entry in reversed(self.history):
            if entry['role'] in COLORS:
                QApplication.clipboard().setText(entry['text'])
                self.status.setText('Ответ скопирован')
                return
        self.status.setText('Пока нет ответа для копирования')

    def export_chat(self):
        if not self.history:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, 'Экспорт диалога', 'dialog.md', 'Markdown (*.md)'
        )
        if not path:
            return
        try:
            content = '\n\n'.join(f'## {e["role"]}\n\n{e["text"]}' for e in self.history)
            Path(path).write_text(content + '\n', encoding='utf-8')
            self.status.setText('Диалог экспортирован')
        except OSError as error:
            QMessageBox.warning(self, 'Экспорт', str(error))

    def review_run(self, path):
        try:
            run = Path(path)
            guard.bound_manifest(run, self.project)
            if guard.changes(run):
                ReviewDialog(run, self.project, self).exec()
            else:
                guard.mark_state(run, 'no_changes')
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'Проверка правок', str(error))

    def pending_runs(self):
        runs = []
        if not self.project:
            return runs
        for path in (DATA / 'runs').glob('run-*'):
            try:
                info = guard.manifest(path)
                if info['project'] == str(self.project) and info['state'] == 'ready':
                    runs.append(path)
            except (OSError, ValueError, KeyError):
                continue
        runs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return runs

    def pending_review(self):
        if self.busy or not self.project:
            return
        runs = self.pending_runs()
        if not runs:
            QMessageBox.information(self, 'Правки', 'Ожидающих проверки изменений нет.')
            return
        labels = [
            f'{datetime.fromtimestamp(p.stat().st_mtime):%d.%m.%Y %H:%M:%S}  ·  {p.name}'
            for p in runs
        ]
        choice, ok = QInputDialog.getItem(self, 'Правки', 'Выбери запуск', labels, 0, False)
        if ok:
            self.review_run(str(runs[labels.index(choice)]))

    def rollback_review(self):
        if self.busy or not self.project:
            return
        runs = []
        for path in (DATA / 'runs').glob('run-*'):
            try:
                info = guard.manifest(path)
                if info['project'] == str(self.project) and info['state'] == 'applied':
                    runs.append(path)
            except (OSError, ValueError, KeyError):
                continue
        runs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        if not runs:
            QMessageBox.information(self, 'Откат', 'Применённых правок для отката нет.')
            return
        labels = [
            f'{datetime.fromtimestamp(p.stat().st_mtime):%d.%m.%Y %H:%M:%S}  ·  {p.name}'
            for p in runs
        ]
        choice, ok = QInputDialog.getItem(self, 'Откат', 'Выбери набор правок', labels, 0, False)
        if not ok:
            return
        if (
            QMessageBox.question(self, 'Откат', 'Восстановить файлы до выбранных правок?')
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            guard.rollback(runs[labels.index(choice)], self.project)
            self.status.setText('Правки отменены')
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'Откат невозможен', str(error))

    def submit(self):
        if self.busy:
            return
        if not self.project:
            if not self.system_access.isChecked():
                QMessageBox.information(self, 'Проект', 'Сначала открой папку проекта.')
                return
            try:
                workspace = DATA / 'system-workspace'
                workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
                if workspace.is_symlink():
                    raise ValueError('Системная папка не должна быть ссылкой.')
                self.project = workspace.resolve()
                self.history = load_history(self.project)
                self.folder_label.setText('Системные задачи')
                self.redraw()
            except (OSError, ValueError) as error:
                self.project = None
                QMessageBox.warning(self, 'Системная папка', str(error))
                return
        if self.pending_runs():
            QMessageBox.information(
                self,
                'Ожидают проверки правки',
                'Сначала примени или отклони предыдущие правки через «Проверить правки».',
            )
            return
        question = self.input.toPlainText().strip()
        if not question:
            return
        command = COMMANDS[self.model]
        path = executable(command[0])
        if not path:
            QMessageBox.warning(self, 'CLI', f'{command[0]} не найден.')
            return
        try:
            command = agents.build_command(
                self.model,
                command,
                self.settings.value('model_id/' + self.model, ''),
                self.profile.currentIndex(),
            )
            skills = agents.load_skills(DATA)
            selected = self.settings.value('skills', [], type=list)
            instructions = [skills[name] for name in selected if name in skills]
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'Настройки модели', str(error))
            return
        host_access = self.system_access.isChecked()
        if host_access and not self.system_access_confirmed:
            answer = QMessageBox.warning(
                self,
                'Доступ к системе',
                'Все три CLI смогут выполнять команды и менять файлы с правами вашего пользователя, '
                'включая файлы вне проекта. Используйте этот режим только для доверенных задач.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.system_access_confirmed = True
        if host_access:
            command = system_command(self.model, command)
        elif self.system_access.readonly():
            command = agent_tasks.read_only_command(self.model, command)
        prompt = make_prompt(self.history if self.context_box.isChecked() else [], question)
        if host_access:
            desktop = QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.DesktopLocation
            )
            prompt += '\n\n' + system_context(Path.home(), desktop)
        if instructions:
            prompt += '\n\nВыбранные навыки:\n' + '\n\n'.join(instructions)
        isolated = not host_access
        if isolated and not sandbox.available():
            QMessageBox.warning(
                self,
                'Песочница',
                'Bubblewrap недоступен. Для запуска без изоляции включите доступ к системе.',
            )
            return
        model, project = self.model, self.project
        self.input.clear()
        self.write('Ты', question)
        self.busy = True
        self.cancelled.clear()
        self.started = time.monotonic()
        self.timer.start()
        self.stop_button.setEnabled(True)
        self.stop_button.show()
        self.send.setDisabled(True)
        self.folder_button.setDisabled(True)
        self.pending_button.setDisabled(True)
        self.rollback_button.setDisabled(True)
        for button in self.buttons.values():
            button.setDisabled(True)
        self.status.setText(f'{model} работает…')
        args = [path, *command[1:]]
        fallback = []
        if not host_access and self.settings.value('tools/fallback', False, type=bool):
            for candidate, base in COMMANDS.items():
                if candidate == model:
                    continue
                cli = executable(base[0])
                if not cli:
                    continue
                configured = agents.build_command(
                    candidate,
                    [cli, *base[1:]],
                    self.settings.value('model_id/' + candidate, ''),
                    self.settings.value('profile/' + candidate, 0, type=int),
                )
                if self.system_access.readonly():
                    configured = agent_tasks.read_only_command(candidate, configured)
                fallback.append((candidate, configured))
        activity_log.record(DATA, 'chat', model, 'started')
        threading.Thread(
            target=self.run,
            args=(args, prompt, model, project, question, isolated, fallback),
            daemon=True,
        ).start()

    def run(self, args, prompt, model, project, question, isolated, fallback):
        try:
            provider, output, error, run = agent_tasks.chat_job(
                [(model, args), *fallback],
                prompt,
                project,
                DATA,
                self.cancelled,
                isolated,
                lambda proc: setattr(self, 'process', proc),
                self.events.notice.emit,
            )
            activity_log.record(DATA, 'chat', provider, 'failed' if error else 'finished')
            self.events.finished.emit(provider, question, output, error)
            if run and not error:
                self.events.review.emit(run)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self.events.finished.emit(model, question, '', str(error))
        finally:
            self.process = None

    def terminate_process(self):
        process = self.process
        if process is None or process.poll() is not None:
            return
        try:
            if os.name == 'posix':
                os.killpg(process.pid, signal.SIGKILL)
            else:
                subprocess.run(
                    ['taskkill', '/PID', str(process.pid), '/T', '/F'],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
                if process.poll() is None:
                    process.kill()
        except (OSError, subprocess.SubprocessError):
            try:
                process.kill()
            except OSError:
                pass

    def stop(self):
        self.cancelled.set()
        self.terminate_process()
        self.stop_button.setEnabled(False)
        self.stop_button.hide()

    def update_elapsed(self):
        elapsed = int(time.monotonic() - self.started)
        self.status.setText(f'{self.model} работает…  {elapsed // 60:02d}:{elapsed % 60:02d}')

    def finished(self, model, question, output, error):
        self.timer.stop()
        self.stop_button.setEnabled(False)
        self.stop_button.hide()
        self.busy = False
        if not error and model in COMMANDS and model != self.model:
            self.select(model)
        self.send.setEnabled(True)
        self.folder_button.setEnabled(True)
        self.pending_button.setEnabled(True)
        self.rollback_button.setEnabled(True)
        for button in self.buttons.values():
            button.setEnabled(True)
        self.status.setText('Ошибка CLI' if error else 'Готов к работе')
        if not error:
            self.history.append({'role': 'Ты', 'text': question})
        if output:
            self.history.append({'role': model, 'text': output})
            self.write(model, output)
        if error:
            self.write('Ошибка', error)
            if not self.input.toPlainText().strip():
                self.input.setPlainText(question)
        try:
            save_history(self.project, self.history)
        except OSError as exc:
            QMessageBox.warning(self, 'История', str(exc))

    def closeEvent(self, event):
        if self.busy:
            answer = QMessageBox.question(
                self, 'Запрос выполняется', 'Остановить запрос и закрыть приложение?'
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.stop()
        event.accept()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    if os.name == 'nt':
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('AgregatAI.Desktop')
    app.setDesktopFileName('agregat-ai')
    app.setWindowIcon(
        QIcon(str(BASE / 'assets' / ('agregat-ai.ico' if os.name == 'nt' else 'agregat-ai.svg')))
    )
    app.setStyleSheet(
        theme_sheet(STYLE, QSettings('Agregat', 'AgregatAI').value('tools/theme', 'Графит'))
    )
    window = Window()
    window.show()
    sys.exit(app.exec())
