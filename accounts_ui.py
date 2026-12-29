"""Official CLI sign-in and registration shortcuts."""

import re

from PySide6.QtCore import QProcess, QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QComboBox,
    QVBoxLayout,
    QScrollArea,
    QWidget,
)
from ui_components import DialogHeader, dialog_footer

PROVIDERS = {
    'Codex': {
        'cli': 'codex',
        'login': ['login'],
        'status': ['login', 'status'],
        'signup': 'https://auth.openai.com/create-account',
        'hosts': {'auth.openai.com', 'chatgpt.com', 'platform.openai.com'},
    },
    'Kiro': {
        'cli': 'kiro-cli',
        'login': ['login', '--license', 'free', '--use-device-flow'],
        'status': ['whoami', '--format', 'json'],
        'signup': 'https://kiro.dev/',
        'hosts': {
            'kiro.dev',
            'app.kiro.dev',
            'auth.kiro.dev',
            'aws.amazon.com',
            'signin.aws.amazon.com',
            'device.sso.us-east-1.amazonaws.com',
            'view.awsapps.com',
            'builder.aws.com',
        },
    },
    'Google': {
        'cli': 'agy',
        'login': ['login'],
        'status': ['login', '--status'],
        'signup': 'https://accounts.google.com/signup',
        'hosts': {'accounts.google.com', 'antigravity.google', 'www.antigravity.google'},
    },
}


def login_url(text, hosts):
    clean = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', text)
    for candidate in re.findall(r'https://[^\s\x1b<>]+', clean):
        url = QUrl(candidate.rstrip('.,)'))
        if url.host().lower() in hosts:
            return url
    return None


class AccountCard(QFrame):
    def __init__(self, name, executable, parent=None):
        super().__init__(parent)
        self.name, self.config = name, PROVIDERS[name]
        self.cli = executable(self.config['cli'])
        self.url = None
        self.buffer = ''
        self.setObjectName('accountCard')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        heading = QHBoxLayout()
        title = QLabel(name)
        title.setObjectName('sectionTitle')
        heading.addWidget(title)
        heading.addStretch()
        self.status = QLabel('Проверка аккаунта…' if self.cli else 'CLI не найден')
        self.status.setObjectName('dialogSubtitle')
        self.status.setWordWrap(True)
        heading.addWidget(self.status)
        layout.addLayout(heading)
        row = QHBoxLayout()
        self.login_button = QPushButton('Войти')
        self.login_button.setObjectName('primaryAction')
        self.signup_button = QPushButton('Создать аккаунт')
        self.open_button = QPushButton('Открыть вход')
        self.cancel_button = QPushButton('Отменить вход')
        self.open_button.hide()
        self.cancel_button.hide()
        self.method = None
        if name == 'Kiro':
            self.method = QComboBox()
            self.method.addItem('Google', 'google')
            self.method.addItem('GitHub', 'github')
            self.method.addItem('AWS Builder ID', '')
            row.addWidget(self.method)
        row.addWidget(self.login_button)
        row.addWidget(self.signup_button)
        row.addWidget(self.open_button)
        row.addWidget(self.cancel_button)
        row.addStretch()
        layout.addLayout(row)
        self.login_detail = QLabel()
        self.login_detail.setTextFormat(Qt.TextFormat.PlainText)
        self.login_detail.setWordWrap(True)
        self.login_detail.hide()
        layout.addWidget(self.login_detail)
        self.login_button.setEnabled(bool(self.cli))
        self.login_button.clicked.connect(self.login)
        self.signup_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(self.config['signup']))
        )
        self.open_button.clicked.connect(lambda: self.url and QDesktopServices.openUrl(self.url))
        self.cancel_button.clicked.connect(self.cancel)
        self.check = QProcess(self)
        self.check.finished.connect(self.checked)
        self.check.errorOccurred.connect(self.check_error)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_login)
        self.process.finished.connect(self.login_finished)
        self.process.errorOccurred.connect(self.login_error)
        if self.cli:
            self.check.start(self.cli, self.config['status'])

    def checked(self, code, status):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self.status.setText('●  Вход выполнен' if code == 0 else '○  Вход не выполнен')

    def check_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.status.setText('Не удалось проверить вход')

    def login(self):
        if not self.cli or self.process.state() != QProcess.ProcessState.NotRunning:
            return
        self.buffer = ''
        self.url = None
        self.login_button.setEnabled(False)
        self.signup_button.setEnabled(False)
        self.cancel_button.show()
        self.status.setText('Ожидание входа в браузере…')
        args = list(self.config['login'])
        if self.method:
            self.method.setEnabled(False)
            if self.method.currentData():
                args.extend(['--social', self.method.currentData()])
        self.process.start(self.cli, args)

    def read_login(self):
        self.buffer += bytes(self.process.readAllStandardOutput()).decode('utf-8', 'replace')
        # Only parse complete lines so a URL split across reads is never opened early.
        complete = self.buffer.rsplit('\n', 1)[0] if '\n' in self.buffer else ''
        if self.name == 'Kiro':
            self.login_detail.setText(re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', self.buffer)[-1800:])
            self.login_detail.show()
        if not self.url:
            url = login_url(complete, self.config['hosts'])
            if url:
                self.url = url
                self.open_button.show()
                QDesktopServices.openUrl(url)

    def login_finished(self, code, status):
        self.login_button.setEnabled(True)
        self.signup_button.setEnabled(True)
        self.open_button.hide()
        self.cancel_button.hide()
        self.status.setText(
            '●  Вход выполнен' if code == 0 else 'Вход не завершён. Можно повторить.'
        )
        self.buffer = ''
        self.login_detail.hide()
        if self.method:
            self.method.setEnabled(True)
        if code != 0:
            detail = bytes(self.process.readAllStandardOutput()).decode('utf-8', 'replace').strip()
            if detail:
                self.status.setText('Вход не завершён: ' + detail[-300:])

    def login_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.login_finished(1, None)
            self.status.setText('Не удалось запустить CLI')

    def cancel(self):
        self.process.kill()

    def stop(self):
        for process in (self.check, self.process):
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(1000)


class AccountsDialog(QDialog):
    def __init__(self, executable, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Аккаунты')
        self.resize(780, 500)
        self.setMinimumSize(540, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(14)
        layout.addWidget(
            DialogHeader(
                'Аккаунты', 'Подключите CLI к своим аккаунтам. Пароли вводятся на сайте провайдера.'
            )
        )
        scroll = QScrollArea()
        scroll.setObjectName('dialogScroll')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        contents = QWidget()
        contents.setObjectName('dialogScrollContents')
        cards_layout = QVBoxLayout(contents)
        cards_layout.setContentsMargins(0, 0, 4, 0)
        cards_layout.setSpacing(10)
        self.cards = []
        for name in PROVIDERS:
            card = AccountCard(name, executable)
            self.cards.append(card)
            cards_layout.addWidget(card)
        cards_layout.addStretch()
        scroll.setWidget(contents)
        layout.addWidget(scroll, 1)
        footer = QWidget()
        actions = QHBoxLayout(footer)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addStretch()
        close = QPushButton('Закрыть')
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        dialog_footer(layout, footer)

    def done(self, result):
        for card in self.cards:
            card.stop()
        super().done(result)
