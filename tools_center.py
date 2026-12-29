"""Compact tools window for optional workflows."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QProcess, Qt, Signal
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QWidget,
    QLabel,
    QPushButton,
    QComboBox,
    QPlainTextEdit,
    QLineEdit,
    QCheckBox,
    QFileDialog,
    QFileSystemModel,
    QTreeView,
    QSplitter,
    QMessageBox,
    QFrame,
    QScrollArea,
)

from tool_navigation import ToolNavigation, TOOLS_STYLE
from battle_ui import BattlePage
from ui_components import DialogHeader

import activity_log
import quota_probe
import agent_tasks
import workspace_guard as guard


class Bridge(QObject):
    result = Signal(str, str)
    done = Signal(str)
    voice = Signal(str)
    quota = Signal(str)


class DiffColors(QSyntaxHighlighter):
    def highlightBlock(self, text):
        colors = {'+': '#64cc9b', '-': '#f18b86', '@': '#89aaf0'}
        if text[:1] in colors:
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(colors[text[0]]))
            self.setFormat(0, len(text), fmt)


def theme_sheet(base, theme):
    palettes = {
        'Графит': {},
        'Полночь': {
            '#17191e': '#121827',
            '#1e2128': '#192235',
            '#191e24': '#182131',
            '#20242c': '#1c2638',
            '#20272d': '#1b2938',
            '#a7e6c5': '#a3c4ff',
            '#c1f3d7': '#c4d8ff',
            '#303943': '#293952',
        },
        'Тёплый': {
            '#17191e': '#211b19',
            '#1e2128': '#29211e',
            '#191e24': '#251e1b',
            '#20242c': '#302622',
            '#20272d': '#302824',
            '#a7e6c5': '#e9c097',
            '#c1f3d7': '#f4d5b6',
        },
    }
    for old, new in palettes.get(theme, {}).items():
        base = base.replace(old, new)
    return base


class ToolsCenter(QDialog):
    def __init__(self, window, data, providers, executable, commands, settings, base_style):
        super().__init__(window)
        self.window, self.data = window, data
        self.providers, self.executable = list(providers), executable
        self.commands, self.settings, self.base_style = commands, settings, base_style
        self.cancel = threading.Event()
        self.running = False
        self.voice_stop = threading.Event()
        self.voice_running = False
        self.bridge = Bridge(self)
        self.bridge.result.connect(self.add_result)
        self.bridge.done.connect(self.task_done)
        self.bridge.voice.connect(self.voice_done)
        self.bridge.quota.connect(self.quota_result)
        self.pending_runs = []
        self.console_process = QProcess(self)
        self.console_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.console_process.readyReadStandardOutput.connect(self.console_read)
        self.console_process.finished.connect(self.console_done)
        self.console_process.errorOccurred.connect(self.console_error)
        self.setWindowTitle('Инструменты · Agregat')
        self.setObjectName('toolsCenter')
        self.setStyleSheet(
            theme_sheet(base_style + TOOLS_STYLE, settings.value('tools/theme', 'Графит'))
        )
        self.resize(960, 680)
        self.setMinimumSize(760, 510)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 22)
        layout.setSpacing(18)
        layout.addWidget(
            DialogHeader('Инструменты', 'Агенты, файлы и управление рабочим пространством.')
        )
        tabs = ToolNavigation()
        self.tabs = tabs
        layout.addWidget(tabs, 1)
        tasks = QWidget()
        box = QVBoxLayout(tasks)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        note = QLabel('Отдельные копии проекта · Каждый агент расходует свой лимит')
        note.setObjectName('toolsHint')
        note.setWordWrap(True)
        box.addWidget(note)
        self.task_mode = QComboBox()
        self.task_mode.addItems(
            ['Сравнить ответы', 'Команда: разработка → проверка → тесты', 'Параллельные задачи']
        )
        mode_label = QLabel('Режим работы')
        mode_label.setObjectName('toolsField')
        box.addWidget(mode_label)
        box.addWidget(self.task_mode)
        self.task_prompt = QPlainTextEdit()
        self.task_prompt.setPlaceholderText(
            'Опиши задачу. Для параллельных задач — одна задача на строку.'
        )
        self.task_prompt.setMinimumHeight(85)
        self.task_prompt.setMaximumHeight(125)
        prompt_label = QLabel('Задача')
        prompt_label.setObjectName('toolsField')
        box.addWidget(prompt_label)
        box.addWidget(self.task_prompt)
        roles = QHBoxLayout()
        self.role_boxes = []
        self.role_labels = []
        for label, provider in zip(['Разработка', 'Проверка', 'Тесты'], self.providers):
            col = QVBoxLayout()
            role_label = QLabel('Агент ' + str(len(self.role_boxes) + 1) + ' · ' + label)
            self.role_labels.append(role_label)
            col.addWidget(role_label)
            combo = QComboBox()
            combo.addItems(self.providers)
            combo.setCurrentText(provider)
            col.addWidget(combo)
            roles.addLayout(col)
            self.role_boxes.append(combo)
        box.addLayout(roles)
        self.task_mode.currentIndexChanged.connect(self.update_roles)
        self.update_roles(self.task_mode.currentIndex())
        row = QHBoxLayout()
        self.start = QPushButton('Запустить')
        self.start.setObjectName('toolsPrimary')
        self.stop = QPushButton('Стоп')
        self.review = QPushButton('Проверить правки')
        self.stop.setEnabled(False)
        self.review.setEnabled(False)
        self.start.clicked.connect(self.start_task)
        self.stop.clicked.connect(self.cancel_task)
        self.review.clicked.connect(self.review_task)
        for w in (self.start, self.stop, self.review):
            row.addWidget(w)
        row.addStretch()
        box.addLayout(row)
        self.task_output = QPlainTextEdit()
        self.task_output.setReadOnly(True)
        self.task_output.setMinimumHeight(105)
        self.task_output.setPlaceholderText('Здесь появятся результаты запуска.')
        result_label = QLabel('Результат')
        result_label.setObjectName('toolsField')
        box.addWidget(result_label)
        box.addWidget(self.task_output, 1)
        task_scroll = QScrollArea()
        task_scroll.setWidgetResizable(True)
        task_scroll.setFrameShape(QFrame.Shape.NoFrame)
        task_scroll.setObjectName('toolsScroll')
        task_scroll.setWidget(tasks)
        tabs.addTab(task_scroll, 'Агенты')
        files = QWidget()
        fl = QVBoxLayout(files)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(8)
        self.tree = QTreeView()
        self.fs = QFileSystemModel(self)
        self.fs.setReadOnly(True)
        self.tree.setModel(self.fs)
        self.tree.setHeaderHidden(True)
        for col in (1, 2, 3):
            self.tree.hideColumn(col)
        self.file_view = QPlainTextEdit()
        self.file_view.setReadOnly(True)
        split = QSplitter()
        tree_panel = QWidget()
        tree_layout = QVBoxLayout(tree_panel)
        tree_layout.setContentsMargins(0, 0, 5, 0)
        tree_title = QLabel('Проект')
        tree_title.setObjectName('toolsSection')
        tree_layout.addWidget(tree_title)
        tree_layout.addWidget(self.tree)
        preview_panel = QWidget()
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(5, 0, 0, 0)
        preview_title = QLabel('Просмотр')
        preview_title.setObjectName('toolsSection')
        preview_layout.addWidget(preview_title)
        self.file_view.setObjectName('codeView')
        preview_layout.addWidget(self.file_view)
        split.addWidget(tree_panel)
        split.addWidget(preview_panel)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 2)
        self.file_view.setPlaceholderText('Выберите файл для просмотра.')
        fl.addWidget(split)
        self.tree.clicked.connect(self.preview_file)
        project = window.project
        if project and not self.is_system_project(project):
            self.fs.setRootPath(str(project))
            self.tree.setRootIndex(self.fs.index(str(project)))
        else:
            tree_panel.hide()
            self.file_view.setPlainText('Сначала открой проект в основном окне.')
        tabs.addTab(files, 'Файлы')
        console = QWidget()
        cl = QVBoxLayout(console)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(10)
        console_hint = QLabel('Команды выполняются с правами пользователя · Вывод до 1 МБ')
        console_hint.setObjectName('toolsHint')
        console_hint.setWordWrap(True)
        cl.addWidget(console_hint)
        self.console_output = QPlainTextEdit()
        self.console_output.setReadOnly(True)
        self.console_output.setObjectName('codeView')
        self.console_output.setPlaceholderText('Вывод команд появится здесь.')
        cl.addWidget(self.console_output)
        self.console_input = QLineEdit()
        self.console_input.setPlaceholderText('Команда оболочки…')
        self.console_input.returnPressed.connect(self.console_run)
        cl.addWidget(self.console_input)
        cr = QHBoxLayout()
        run = QPushButton('Выполнить')
        run.setObjectName('toolsPrimary')
        run.clicked.connect(self.console_run)
        stop = QPushButton('Остановить')
        stop.clicked.connect(self.console_stop)
        terminal = QPushButton('Открыть терминал')
        terminal.clicked.connect(self.open_terminal)
        cr.addWidget(run)
        cr.addWidget(stop)
        cr.addWidget(terminal)
        cr.addStretch()
        cl.addLayout(cr)
        self.console_confirmed = False
        self.console_bytes = 0
        tabs.addTab(console, 'Консоль')
        activity = QWidget()
        al = QVBoxLayout(activity)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(10)
        self.activity_view = QPlainTextEdit()
        self.activity_view.setReadOnly(True)
        self.activity_view.setObjectName('codeView')
        self.activity_view.setPlaceholderText('История пока пуста.')
        al.addWidget(self.activity_view)
        refresh = QPushButton('Обновить историю')
        refresh.clicked.connect(self.refresh_activity)
        al.addWidget(refresh, 0, Qt.AlignmentFlag.AlignLeft)
        self.refresh_activity()
        tabs.addTab(activity, 'История')
        settings_page = QScrollArea()
        settings_page.setWidgetResizable(True)
        settings_page.setFrameShape(QFrame.Shape.NoFrame)
        settings_page.setObjectName('toolsScroll')
        settings_content = QWidget()
        sl = QVBoxLayout(settings_content)
        sl.setContentsMargins(0, 0, 4, 0)
        sl.setSpacing(10)
        settings_page.setWidget(settings_content)

        def section(title, hint):
            card = QFrame()
            card.setObjectName('toolsCard')
            col = QVBoxLayout(card)
            col.setContentsMargins(14, 12, 14, 12)
            col.setSpacing(8)
            label = QLabel(title)
            label.setObjectName('toolsSection')
            col.addWidget(label)
            description = QLabel(hint)
            description.setObjectName('toolsHint')
            description.setWordWrap(True)
            col.addWidget(description)
            sl.addWidget(card)
            return col

        appearance = section('Оформление', 'Цветовая тема приложения.')
        theme = QComboBox()
        theme.addItems(['Графит', 'Полночь', 'Тёплый'])
        theme.setCurrentText(settings.value('tools/theme', 'Графит'))
        theme.currentTextChanged.connect(self.change_theme)
        appearance.addWidget(theme)
        behavior = section('Агенты и история', 'Поведение при работе с провайдерами и консолью.')
        self.fallback = QCheckBox('Переходить к другому агенту при лимите')
        self.fallback.setChecked(settings.value('tools/fallback', False, type=bool))
        self.fallback.toggled.connect(lambda x: settings.setValue('tools/fallback', x))
        behavior.addWidget(self.fallback)
        log_commands = QCheckBox('Сохранять текст команд консоли')
        log_commands.setChecked(settings.value('tools/log_commands', False, type=bool))
        log_commands.toggled.connect(lambda x: settings.setValue('tools/log_commands', x))
        log_commands.setToolTip('Команды могут содержать пароли и токены.')
        behavior.addWidget(log_commands)
        voice = section(
            'Голосовой ввод', 'Голос обрабатывается локально. Нужны vosk и sounddevice.'
        )
        default_voice = Path(data) / 'voice-models' / 'vosk-model-small-ru-0.22'
        self.voice_path = QLineEdit(
            settings.value('tools/vosk_model', str(default_voice) if default_voice.is_dir() else '')
        )
        voice.addWidget(self.voice_path)
        voice_actions = QHBoxLayout()
        browse = QPushButton('Выбрать модель Vosk')
        browse.clicked.connect(self.choose_voice)
        voice_actions.addWidget(browse)
        self.voice_button = QPushButton('Записать голос')
        self.voice_button.clicked.connect(self.voice_toggle)
        voice_actions.addWidget(self.voice_button)
        voice_actions.addStretch()
        voice.addLayout(voice_actions)
        quotas = section('Лимиты', 'Проверка обращается к провайдерам и расходует запросы.')
        self.quota_button = QPushButton('Проверить лимиты')
        self.quota_button.clicked.connect(self.check_quota)
        quotas.addWidget(self.quota_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.quota_label = QLabel('Запрос выполняется только по кнопке.')
        self.quota_label.setWordWrap(True)
        self.quota_label.setTextFormat(Qt.TextFormat.PlainText)
        self.quota_label.setObjectName('toolsHint')
        quotas.addWidget(self.quota_label)
        sl.addStretch()
        tabs.addTab(settings_page, 'Параметры')
        self.battle = BattlePage(self.providers, executable, commands, settings, data)
        battle_scroll = QScrollArea()
        battle_scroll.setWidgetResizable(True)
        battle_scroll.setFrameShape(QFrame.Shape.NoFrame)
        battle_scroll.setObjectName('toolsScroll')
        battle_scroll.setWidget(self.battle)
        tabs.addTab(battle_scroll, 'Баттл')

    def update_roles(self, mode):
        names = ['Разработка', 'Проверка', 'Тесты'] if mode == 1 else ['Агент'] * 3
        for i, (label, name) in enumerate(zip(self.role_labels, names)):
            label.setText(f'{i + 1} · {name}')

    def is_system_project(self, path):
        return Path(path).resolve() == (Path(self.data) / 'system-workspace').resolve()

    def change_theme(self, name):
        from PySide6.QtWidgets import QApplication

        self.settings.setValue('tools/theme', name)
        QApplication.instance().setStyleSheet(theme_sheet(self.base_style, name))
        self.setStyleSheet(theme_sheet(self.base_style + TOOLS_STYLE, name))

    def preview_file(self, index):
        path = Path(self.fs.filePath(index))
        project = self.window.project
        if not project or path.is_dir():
            return
        try:
            relative = path.relative_to(project).as_posix()
            guard.safe_path(project, relative)
            with path.open('rb') as stream:
                data = stream.read(256001)
            if len(data) > 256000 or b'\0' in data:
                raise ValueError('Файл слишком большой или двоичный.')
            self.file_view.setPlainText(data.decode('utf-8'))
        except (OSError, ValueError, UnicodeError) as e:
            self.file_view.setPlainText(str(e))

    def start_task(self):
        if self.running:
            return
        project = self.window.project
        prompt = self.task_prompt.toPlainText().strip()
        if not project or not prompt:
            QMessageBox.information(self, 'Задача', 'Открой проект и введи задачу.')
            return
        mode = self.task_mode.currentIndex()
        team = mode == 1
        providers = [c.currentText() for c in self.role_boxes]
        prompts = [prompt] * len(providers)
        if mode == 2:
            prompts = [line.strip() for line in prompt.splitlines() if line.strip()]
            if not 1 <= len(prompts) <= len(providers):
                QMessageBox.information(
                    self, 'Задачи', 'Укажи от одной до трёх задач, каждую с новой строки.'
                )
                return
            providers = providers[: len(prompts)]
        commands = []
        for provider in providers:
            base = self.commands[provider]
            path = self.executable(base[0])
            if not path:
                QMessageBox.warning(self, 'CLI', f'{provider} не установлен.')
                return
            import agent_options as agents

            cmd = agents.build_command(
                provider,
                [path, *base[1:]],
                self.settings.value('model_id/' + provider, ''),
                self.settings.value('profile/' + provider, 0, type=int),
            )
            commands.append((provider, cmd))
        answer = QMessageBox.question(
            self,
            'Запуск агентов',
            f'Будет выполнено {len(commands)} запросов. Каждый расходует лимит. '
            + (
                'CLI получит рабочую копию проекта в песочнице. '
                if self.window.tool_isolation()
                else 'Изоляция ОС недоступна. CLI сохранит права пользователя. '
            )
            + 'Продолжить?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.cancel.clear()
        self.running = True
        self.start.setEnabled(False)
        self.stop.setEnabled(True)
        self.review.setEnabled(False)
        self.pending_runs = []
        self.task_output.clear()
        isolated = self.window.tool_isolation()
        activity_log.record(self.data, 'team' if team else 'compare', outcome='started')

        def worker():
            try:
                if team:
                    stages = [
                        (p, cmd, role)
                        for (p, cmd), role in zip(commands, ['Разработка', 'Проверка', 'Тесты'])
                    ]
                    run, report = agent_tasks.run_team(
                        stages, prompt, project, self.data, self.cancel, isolated
                    )
                    self.bridge.result.emit('Команда', report)
                    self.bridge.done.emit(json.dumps([run]))
                elif mode == 2:
                    runs = []

                    def parallel(item):
                        provider, cmd, task = item
                        try:
                            run, report = agent_tasks.run_team(
                                [(provider, cmd, 'Разработка')],
                                task,
                                project,
                                self.data,
                                self.cancel,
                                isolated,
                            )
                            self.bridge.result.emit(provider, report)
                            return run
                        except Exception as e:
                            self.bridge.result.emit(provider, str(e))
                            return ''

                    with ThreadPoolExecutor(max_workers=3) as pool:
                        runs = list(
                            pool.map(
                                parallel,
                                [(p, cmd, task) for (p, cmd), task in zip(commands, prompts)],
                            )
                        )
                    self.bridge.done.emit(json.dumps([run for run in runs if run]))
                else:

                    def one(item):
                        provider, cmd, task = item
                        try:
                            result = agent_tasks.run_readonly(
                                provider, cmd, task, project, self.data, self.cancel, isolated
                            )
                            self.bridge.result.emit(provider, result)
                        except Exception as e:
                            self.bridge.result.emit(provider, str(e))

                    with ThreadPoolExecutor(max_workers=3) as pool:
                        list(
                            pool.map(
                                one, [(p, cmd, task) for (p, cmd), task in zip(commands, prompts)]
                            )
                        )
                    self.bridge.done.emit('[]')
            except Exception as e:
                self.bridge.result.emit('Ошибка', str(e))
                self.bridge.done.emit('[]')

        threading.Thread(target=worker, daemon=True).start()

    def add_result(self, name, text):
        self.task_output.appendPlainText(f'── {name} ──\n{text}\n')

    def task_done(self, run):
        self.running = False
        try:
            self.pending_runs = json.loads(run) if run else []
        except ValueError:
            self.pending_runs = []
        self.start.setEnabled(True)
        self.stop.setEnabled(False)
        self.review.setEnabled(bool(self.pending_runs))
        activity_log.record(
            self.data, 'agents', outcome='finished' if self.pending_runs else 'ended'
        )

    def cancel_task(self):
        self.cancel.set()
        self.stop.setEnabled(False)

    def review_task(self):
        if self.battle.running:
            QMessageBox.information(self, 'Баттл', 'Дождись завершения баттла или останови его.')
            return
        runs = list(self.pending_runs)
        if runs:
            self.accept()
            for run in runs:
                self.window.review_run(run)

    def open_terminal(self):
        project = self.window.project
        cwd = str(project) if project and not self.is_system_project(project) else str(Path.home())
        try:
            if os.name == 'nt':
                subprocess.Popen(['cmd.exe'], cwd=cwd, creationflags=subprocess.CREATE_NEW_CONSOLE)
            else:
                terminal = shutil.which('x-terminal-emulator') or shutil.which('gnome-terminal')
                if not terminal:
                    raise OSError('Терминал не найден.')
                subprocess.Popen([terminal], cwd=cwd, start_new_session=True)
            activity_log.record(self.data, 'terminal', outcome='started')
        except OSError as exc:
            QMessageBox.warning(self, 'Терминал', str(exc))

    def console_run(self):
        command = self.console_input.text().strip()
        if not command or self.console_process.state() != QProcess.ProcessState.NotRunning:
            return
        if not self.console_confirmed:
            answer = QMessageBox.warning(
                self,
                'Права консоли',
                'Команда выполнится с правами вашего пользователя. Продолжить?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.console_confirmed = True
        self.console_input.clear()
        self.console_output.appendPlainText('> ' + command)
        self.console_bytes = 0
        project = self.window.project
        if project and not self.is_system_project(project):
            self.console_process.setWorkingDirectory(str(project))
        else:
            self.console_process.setWorkingDirectory(str(Path.home()))
        activity_log.record(
            self.data,
            'console',
            outcome='started',
            detail=command if self.settings.value('tools/log_commands', False, type=bool) else '',
        )
        if os.name == 'nt':
            self.console_process.start('cmd.exe', ['/D', '/S', '/C', command])
        else:
            self.console_process.start('/bin/sh', ['-c', command])

    def console_read(self):
        raw = bytes(self.console_process.readAllStandardOutput())
        self.console_bytes += len(raw)
        if self.console_bytes > 1_000_000:
            self.console_process.kill()
            self.console_output.appendPlainText('Лимит вывода достигнут.')
            return
        self.console_output.appendPlainText(raw.decode('utf-8', 'replace'))

    def console_done(self, code, status):
        self.console_output.appendPlainText(f'Код завершения: {code}')
        activity_log.record(self.data, 'console', outcome=str(code))

    def console_error(self, error):
        self.console_output.appendPlainText(self.console_process.errorString())

    def console_stop(self):
        self.console_process.kill()

    def refresh_activity(self):
        entries = activity_log.recent(self.data)
        self.activity_view.setPlainText(
            '\n'.join(
                f'{e.get("time", "")}  {e.get("action", "")}  {e.get("provider", "")}  {e.get("outcome", "")}  {e.get("detail", "")}'
                for e in reversed(entries)
            )
        )

    def choose_voice(self):
        path = QFileDialog.getExistingDirectory(self, 'Папка модели Vosk')
        if path:
            self.voice_path.setText(path)
            self.settings.setValue('tools/vosk_model', path)

    def voice_toggle(self):
        if self.voice_running:
            self.voice_stop.set()
            return
        path = self.voice_path.text().strip()
        if not path or not Path(path).is_dir():
            QMessageBox.information(self, 'Голос', 'Выбери папку локальной модели Vosk.')
            return
        try:
            from voice_runtime import audio_backend

            sounddevice = audio_backend(self.data)
            import vosk
        except (ImportError, OSError):
            QMessageBox.information(
                self, 'Голос', 'Установи vosk и sounddevice в окружение Agregat.'
            )
            return
        self.settings.setValue('tools/vosk_model', path)
        self.voice_stop.clear()
        self.voice_running = True
        self.voice_button.setText('Остановить запись')

        def record():
            try:
                import queue

                q = queue.Queue(maxsize=100)
                recognizer = vosk.KaldiRecognizer(vosk.Model(path), 16000)

                def callback(indata, frames, time_info, status):
                    try:
                        q.put_nowait(bytes(indata))
                    except queue.Full:
                        pass

                parts = []
                import time

                end = time.monotonic() + 30
                with sounddevice.RawInputStream(
                    samplerate=16000, blocksize=4000, dtype='int16', channels=1, callback=callback
                ):
                    while not self.voice_stop.is_set() and time.monotonic() < end:
                        try:
                            if recognizer.AcceptWaveform(q.get(timeout=0.3)):
                                parts.append(json.loads(recognizer.Result()).get('text', ''))
                        except queue.Empty:
                            pass
                parts.append(json.loads(recognizer.FinalResult()).get('text', ''))
                self.bridge.voice.emit(' '.join(filter(None, parts)))
            except Exception as e:
                self.bridge.voice.emit('Ошибка: ' + str(e))

        threading.Thread(target=record, daemon=True).start()

    def voice_done(self, text):
        self.voice_running = False
        self.voice_button.setText('Записать голос')
        if text.startswith('Ошибка:'):
            QMessageBox.warning(self, 'Голос', text)
        elif text:
            self.window.input.insertPlainText(text)
            self.window.input.setFocus()
            if getattr(self, 'quick_voice', False):
                self.accept()

    def check_quota(self):
        jobs = [
            (provider, self.executable(name))
            for provider, name in [('Codex', 'codex'), ('Google', 'agy'), ('Kiro', 'kiro-cli')]
        ]
        self.quota_running = True
        self.quota_button.setEnabled(False)
        self.quota_label.setText('Запрашиваю данные CLI…')

        def worker():
            results = []
            for provider, path in jobs:
                if not path:
                    results.append(provider + ': CLI не найден')
                    continue
                try:
                    results.append(provider + ': ' + quota_probe.read_limits(provider, path))
                except (
                    OSError,
                    ValueError,
                    TypeError,
                    AttributeError,
                    subprocess.SubprocessError,
                ) as exc:
                    results.append(provider + ': данные недоступны (' + type(exc).__name__ + ')')
            self.bridge.quota.emit('\n\n'.join(results))

        threading.Thread(target=worker, daemon=True).start()

    def quota_result(self, text):
        self.quota_running = False
        self.quota_label.setText(text)
        self.quota_button.setEnabled(True)

    def closeEvent(self, event):
        if (
            self.running
            or self.voice_running
            or self.battle.running
            or getattr(self, 'quota_running', False)
        ):
            self.cancel.set()
            self.voice_stop.set()
            self.battle.stop()
            QMessageBox.information(
                self, 'Инструменты', 'Остановка запрошена. Закрой окно после завершения.'
            )
            event.ignore()
            return
        self.console_stop()
        if (
            hasattr(self, '_quota_process')
            and self._quota_process.state() != QProcess.ProcessState.NotRunning
        ):
            self._quota_process.kill()
        super().closeEvent(event)

    def reject(self):
        if (
            self.running
            or self.voice_running
            or self.battle.running
            or getattr(self, 'quota_running', False)
        ):
            self.cancel.set()
            self.voice_stop.set()
            self.battle.stop()
            QMessageBox.information(self, 'Инструменты', 'Остановка запрошена. Дождись завершения.')
            return
        self.console_stop()
        super().reject()

    def accept(self):
        if self.battle.running:
            self.battle.stop()
            QMessageBox.information(self, 'Баттл', 'Остановка запрошена. Дождись завершения.')
            return
        super().accept()
