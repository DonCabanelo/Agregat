import re

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QInputDialog,
    QFileDialog,
    QFrame,
    QSplitter,
)
from pathlib import Path
from PySide6.QtCore import Qt
from agent_options import load_skills, save_skills, model_catalog, PROFILES
from tool_navigation import ToolNavigation as SettingsPages
from ui_components import DialogHeader, dialog_footer


class PluginManager(QWidget):
    def __init__(self, executable, parent=None):
        super().__init__(parent)
        self.executable = executable
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        provider_label = QLabel('Провайдер')
        provider_label.setObjectName('fieldLabel')
        layout.addWidget(provider_label)
        self.provider = QComboBox()
        self.provider.addItems(['Codex', 'Google', 'Kiro'])
        self.provider.currentTextChanged.connect(self.update_provider)
        layout.addWidget(self.provider)
        target_label = QLabel('Идентификатор плагина')
        target_label.setObjectName('fieldLabel')
        layout.addWidget(target_label)
        self.target = QLineEdit()
        self.target.setPlaceholderText('Имя плагина@маркетплейс')
        layout.addWidget(self.target)
        row = QHBoxLayout()
        self.list_button = QPushButton('Список')
        self.install_button = QPushButton('Установить')
        self.install_button.setObjectName('primaryAction')
        row.addWidget(self.list_button)
        row.addWidget(self.install_button)
        row.addStretch()
        layout.addLayout(row)
        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText('Здесь появится вывод CLI.')
        layout.addWidget(self.output)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.finished.connect(self.done)
        self.process.errorOccurred.connect(self.process_error)
        self.list_button.clicked.connect(self.list_plugins)
        self.install_button.clicked.connect(self.install)

    def update_provider(self, provider):
        self.list_button.setText('Справка' if provider == 'Kiro' else 'Список')
        self.target.setPlaceholderText(
            'Имя Power' if provider == 'Kiro' else 'Имя плагина@маркетплейс'
        )

    def start(self, args):
        name = {'Codex': 'codex', 'Google': 'agy', 'Kiro': 'kiro-cli'}[self.provider.currentText()]
        path = self.executable(name)
        if not path:
            self.output.setPlainText('CLI не найден.')
            return
        self.output.clear()
        self.list_button.setEnabled(False)
        self.install_button.setEnabled(False)
        self.provider.setEnabled(False)
        self.process.start(path, args)

    def list_plugins(self):
        args = ['powers', '--help'] if self.provider.currentText() == 'Kiro' else ['plugin', 'list']
        self.start(args)

    def install(self):
        target = self.target.text().strip()
        if not target or target.startswith('-') or not re.fullmatch(r'[\w.@/:-]+', target):
            self.output.setPlainText('Укажи корректный идентификатор плагина.')
            return
        if (
            QMessageBox.question(
                self,
                'Установка плагина',
                'Плагин может выполнять код и подключать внешние сервисы. Установить из выбранного источника?',
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        if self.provider.currentText() == 'Kiro':
            self.start(['powers', 'install', target])
        else:
            verb = 'add' if self.provider.currentText() == 'Codex' else 'install'
            self.start(['plugin', verb, target])

    def read_output(self):
        self.output.moveCursor(self.output.textCursor().MoveOperation.End)
        self.output.insertPlainText(
            bytes(self.process.readAllStandardOutput()).decode('utf-8', 'replace')
        )

    def done(self, code, status):
        self.read_output()
        self.output.append(f'\nКод завершения: {code}')
        self.list_button.setEnabled(True)
        self.install_button.setEnabled(True)
        self.provider.setEnabled(True)

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.output.setPlainText(self.process.errorString())
            self.list_button.setEnabled(True)
            self.install_button.setEnabled(True)
            self.provider.setEnabled(True)


class OptionsDialog(QDialog):
    def __init__(self, settings, data, executable, parent=None):
        super().__init__(parent)
        self.settings, self.data = settings, data
        self.setWindowTitle('Настройки Agregat')
        self.resize(880, 600)
        self.setMinimumSize(690, 460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(14)
        layout.addWidget(DialogHeader('Настройки', 'Модели, навыки и расширения Agregat.'))
        tabs = SettingsPages()
        layout.addWidget(tabs, 1)
        models = QWidget()
        model_layout = QVBoxLayout(models)
        model_layout.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName('dialogSection')
        form = QFormLayout(card)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(12)
        model_layout.addWidget(card)
        model_layout.addStretch()
        self.provider = QComboBox()
        self.provider.addItems(['Codex', 'Google', 'Kiro'])
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.lineEdit().setPlaceholderText('По умолчанию (CLI)')
        self.profile = QComboBox()
        self.profile.addItems(PROFILES)
        form.addRow('Провайдер', self.provider)
        form.addRow('ID модели', self.model)
        form.addRow('Режим', self.profile)
        self.model_note = QLabel()
        self.model_note.setWordWrap(True)
        self.model_note.setObjectName('muted')
        form.addRow(self.model_note)
        self.current_provider = None
        self.provider.currentTextChanged.connect(self.load_model)
        self.load_model('Codex')
        tabs.addTab(models, 'Модели')
        skills = QWidget()
        sl = QVBoxLayout(skills)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(10)
        hint = QLabel('Отметьте навыки для добавления к запросу модели.')
        hint.setObjectName('dialogSubtitle')
        hint.setWordWrap(True)
        sl.addWidget(hint)
        self.skills = load_skills(data)
        self.skill_list = QListWidget()
        self.skill_preview = QTextEdit()
        self.skill_preview.setReadOnly(True)
        self.skill_preview.setPlaceholderText('Выберите навык для просмотра инструкций.')
        skill_split = QSplitter()
        skill_split.addWidget(self.skill_list)
        skill_split.addWidget(self.skill_preview)
        skill_split.setStretchFactor(1, 1)
        sl.addWidget(skill_split, 1)
        self.skill_list.currentItemChanged.connect(self.preview_skill)
        selected = settings.value('skills', [], type=list)
        for name in self.skills:
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if name in selected else Qt.CheckState.Unchecked
            )
            self.skill_list.addItem(item)
        row = QHBoxLayout()
        add = QPushButton('Добавить навык')
        import_button = QPushButton('Импорт SKILL.md')
        edit = QPushButton('Редактировать')
        add.clicked.connect(self.add_skill)
        import_button.clicked.connect(self.import_skill)
        edit.clicked.connect(self.edit_skill)
        row.addWidget(add)
        row.addWidget(import_button)
        row.addWidget(edit)
        row.addStretch()
        sl.addLayout(row)
        tabs.addTab(skills, 'Навыки')
        self.plugins = PluginManager(executable)
        tabs.addTab(self.plugins, 'Плагины')
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText('Сохранить')
        buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName('primaryAction')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Отмена')
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        dialog_footer(layout, buttons)

    def preview_skill(self, item, previous=None):
        self.skill_preview.setPlainText(self.skills.get(item.text(), '') if item else '')

    def store_model(self):
        if self.current_provider:
            self.settings.setValue(
                'model_id/' + self.current_provider, self.model.currentText().strip()
            )
            self.settings.setValue('profile/' + self.current_provider, self.profile.currentIndex())

    def load_model(self, provider):
        # Keep unsaved selections in memory until Save.
        if self.current_provider:
            self.drafts[self.current_provider] = (
                self.model.currentText().strip(),
                self.profile.currentIndex(),
            )
        self.current_provider = provider
        self.model.clear()
        self.model.addItem('')
        self.model_note.setText(
            'Пустой ID использует настройки CLI. Режим «Быстро» снижает усилие рассуждения, '
            '«Высокое рассуждение» повышает его. Доступ зависит от модели и аккаунта.'
        )
        catalog = model_catalog(provider)
        self.model.addItems(catalog)
        value, profile = self.drafts.get(
            provider,
            (
                self.settings.value('model_id/' + provider, ''),
                self.settings.value('profile/' + provider, 0, type=int),
            ),
        )
        self.model.setEditText(value)
        self.profile.setCurrentIndex(profile)

    @property
    def drafts(self):
        if not hasattr(self, '_drafts'):
            self._drafts = {}
        return self._drafts

    def add_skill(self):
        name, ok = QInputDialog.getText(self, 'Новый навык', 'Название')
        name = name.strip()
        if not ok or not name:
            return
        if name in self.skills:
            QMessageBox.warning(self, 'Навык', 'Такое название уже есть.')
            return
        text, ok = QInputDialog.getMultiLineText(self, 'Новый навык', 'Инструкции')
        if ok and text.strip():
            self.skills[name] = text.strip()
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.skill_list.addItem(item)

    def edit_skill(self):
        item = self.skill_list.currentItem()
        if not item:
            return
        name = item.text()
        text, ok = QInputDialog.getMultiLineText(
            self, 'Редактировать навык', name, self.skills[name]
        )
        if ok and text.strip():
            self.skills[name] = text.strip()
            self.preview_skill(item)

    def import_skill(self):
        filename, _ = QFileDialog.getOpenFileName(self, 'Импорт навыка', '', 'Markdown (*.md)')
        if not filename:
            return
        try:
            path = Path(filename)
            if path.stat().st_size > 65536:
                raise ValueError('Файл навыка превышает 64 КБ.')
            text = path.read_text(encoding='utf-8')
            if text.startswith('---\n') and '\n---\n' in text[4:]:
                text = text.split('\n---\n', 1)[1].strip()
            if not text.strip():
                raise ValueError('Файл навыка пуст.')
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'Импорт', str(error))
            return
        name, ok = QInputDialog.getText(self, 'Импорт навыка', 'Название', text=path.parent.name)
        name = name.strip()
        if not ok or not name:
            return
        if name in self.skills:
            QMessageBox.warning(self, 'Импорт', 'Такое название уже есть.')
            return
        self.skills[name] = text.strip()
        item = QListWidgetItem(name)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked)
        self.skill_list.addItem(item)

    def save(self):
        if self.plugins.process.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, 'Плагины', 'Дождись завершения команды плагина.')
            return
        self.drafts[self.current_provider] = (
            self.model.currentText().strip(),
            self.profile.currentIndex(),
        )
        try:
            save_skills(self.data, self.skills)
        except OSError as error:
            QMessageBox.warning(self, 'Навыки', str(error))
            return
        for provider, (model, profile) in self.drafts.items():
            self.settings.setValue('model_id/' + provider, model)
            self.settings.setValue('profile/' + provider, profile)
        selected = [
            self.skill_list.item(i).text()
            for i in range(self.skill_list.count())
            if self.skill_list.item(i).checkState() == Qt.CheckState.Checked
        ]
        self.settings.setValue('skills', selected)
        self.accept()

    def closeEvent(self, event):
        if self.plugins.process.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, 'Плагины', 'Дождись завершения команды плагина.')
            event.ignore()
            return
        super().closeEvent(event)

    def reject(self):
        if self.plugins.process.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, 'Плагины', 'Дождись завершения команды плагина.')
            return
        super().reject()
