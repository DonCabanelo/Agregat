"""Tools center page for a live, turn-by-turn AI debate."""

import html
import random
import threading

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

import agent_options
from battle_mode import run_battle
import sandbox


TOPICS = (
    'Табы или пробелы в Python?',
    'Vim или VS Code?',
    'Тёмная или светлая тема?',
    'Комментарии в коде — искусство или признание поражения?',
    'Картошка в пицце — преступление или шедевр?',
    'Микросервисы или монолит для приложения на троих?',
    'Кто лучше справится с багом в пятницу вечером?',
)


class BattleSignals(QObject):
    turn = Signal(int, str, str)
    finished = Signal(str)


class BattlePage(QWidget):
    def __init__(self, providers, executable, commands, settings, data, parent=None):
        super().__init__(parent)
        self.executable, self.commands, self.settings = executable, commands, settings
        self.data = data
        self.stop_event = threading.Event()
        self.running = False
        self.signals = BattleSignals(self)
        self.signals.turn.connect(self.show_turn)
        self.signals.finished.connect(self.finished)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        label = QLabel('Тема спора')
        label.setObjectName('toolsField')
        layout.addWidget(label)
        self.topic = QLineEdit('Табы или пробелы в Python?')
        self.topic.setMaxLength(400)
        self.topic.setPlaceholderText('Например, какой язык программирования лучше')
        topic_row = QHBoxLayout()
        topic_row.addWidget(self.topic, 1)
        self.random_button = QPushButton('Случайная тема')
        self.random_button.clicked.connect(self.random_topic)
        topic_row.addWidget(self.random_button)
        layout.addLayout(topic_row)
        row = QHBoxLayout()
        self.players = []
        for i, provider in enumerate(providers):
            checkbox = QCheckBox(provider)
            checkbox.setChecked(i < 2)
            checkbox.toggled.connect(self.update_cost)
            self.players.append(checkbox)
            row.addWidget(checkbox)
        row.addStretch()
        row.addWidget(QLabel('Раунды'))
        self.rounds = QComboBox()
        self.rounds.addItems(['1', '2', '3'])
        self.rounds.setCurrentIndex(1)
        self.rounds.currentIndexChanged.connect(self.update_cost)
        row.addWidget(self.rounds)
        layout.addLayout(row)
        self.cost = QLabel()
        self.cost.setObjectName('toolsHint')
        self.cost.setWordWrap(True)
        layout.addWidget(self.cost)
        self.transcript = QTextBrowser()
        self.transcript.setPlaceholderText('Здесь появятся реплики участников по мере ответа.')
        layout.addWidget(self.transcript, 1)
        actions = QHBoxLayout()
        self.start_button = QPushButton('Начать баттл')
        self.start_button.setObjectName('toolsPrimary')
        self.stop_button = QPushButton('Остановить')
        self.stop_button.setEnabled(False)
        self.clear_button = QPushButton('Очистить')
        self.start_button.clicked.connect(self.start)
        self.stop_button.clicked.connect(self.stop)
        self.clear_button.clicked.connect(self.transcript.clear)
        for button in (self.start_button, self.stop_button, self.clear_button):
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        self.status = QLabel('Готов к бою.')
        self.status.setObjectName('toolsHint')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.update_cost()

    def random_topic(self):
        choices = [topic for topic in TOPICS if topic != self.topic.text()]
        self.topic.setText(random.choice(choices))

    def update_cost(self, *_):
        count = sum(p.isChecked() for p in self.players)
        rounds = self.rounds.currentIndex() + 1
        self.cost.setText(
            f'До {count * rounds} запросов к CLI · Каждый расходует лимит провайдера.'
        )
        self.start_button.setEnabled(count >= 2 and not self.running)

    def start(self):
        if self.running:
            return
        topic = self.topic.text().strip()
        selected = [p.text() for p in self.players if p.isChecked()]
        if not topic or len(selected) < 2:
            self.status.setText('Укажи тему и выбери хотя бы двух участников.')
            return
        participants = []
        for provider in selected:
            base = self.commands[provider]
            path = self.executable(base[0])
            if not path:
                QMessageBox.warning(self, 'Баттл', f'{provider}: CLI не найден.')
                return
            command = agent_options.build_command(
                provider,
                [path, *base[1:]],
                self.settings.value('model_id/' + provider, ''),
                self.settings.value('profile/' + provider, 0, type=int),
            )
            participants.append((provider, command))
        rounds = self.rounds.currentIndex() + 1
        isolated = sandbox.available()
        warning = (
            '' if isolated else '\nИзоляция ОС недоступна. CLI получит права вашего пользователя.'
        )
        answer = QMessageBox.question(
            self,
            'Запуск баттла',
            f'Будет до {len(participants) * rounds} запросов к провайдерам.{warning} Начать?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.stop_event.clear()
        self.running = True
        self.transcript.clear()
        self.set_controls(False)
        self.status.setText('Участники готовят реплики…')

        def worker():
            error = ''
            try:
                run_battle(
                    participants,
                    topic,
                    rounds,
                    self.stop_event,
                    self.signals.turn.emit,
                    isolate=isolated,
                    data=self.data,
                )
            except Exception as exc:
                error = str(exc)[:1000]
            self.signals.finished.emit(error)

        threading.Thread(target=worker, daemon=True).start()

    def set_controls(self, enabled):
        self.topic.setEnabled(enabled)
        self.random_button.setEnabled(enabled)
        self.rounds.setEnabled(enabled)
        for player in self.players:
            player.setEnabled(enabled)
        self.start_button.setEnabled(enabled)
        self.stop_button.setEnabled(not enabled)
        self.clear_button.setEnabled(enabled)
        if enabled:
            self.update_cost()

    def stop(self):
        if self.running:
            self.stop_event.set()
            self.stop_button.setEnabled(False)
            self.status.setText('Останавливаю…')

    def show_turn(self, round_number, provider, text):
        colors = {'Codex': '#78d9b3', 'Google': '#a8b8ff', 'Kiro': '#d2a4f7'}
        color = colors.get(provider, '#a8c5b7')
        safe = html.escape(text).replace('\n', '<br>')
        self.transcript.append(
            f'<p style="color:{color}"><b>{html.escape(provider)} · Раунд {round_number}</b></p>'
            f'<p>{safe}</p>'
        )
        self.status.setText(f'Раунд {round_number} · Получена реплика {provider}…')

    def finished(self, error):
        self.running = False
        self.set_controls(True)
        self.status.setText(
            'Остановлено.'
            if self.stop_event.is_set()
            else ('Ошибка: ' + error if error else 'Баттл завершён.')
        )
