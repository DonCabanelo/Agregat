"""CLI permission profiles. System access runs with the current user's OS rights."""

from PySide6.QtWidgets import QComboBox


def system_command(provider, command):
    result = list(command)
    if provider == 'Codex':
        if '--sandbox' in result:
            i = result.index('--sandbox')
            del result[i : i + 2]
        result.insert(2, '--dangerously-bypass-approvals-and-sandbox')
    elif provider == 'Google':
        result = [arg for arg in result if arg != '--sandbox']
        result.insert(
            result.index('-p') if '-p' in result else len(result), '--dangerously-skip-permissions'
        )
    elif provider == 'Kiro':
        result = [arg for arg in result if not arg.startswith('--trust-tools=')]
        result.append('--trust-all-tools')
    return result


def system_context(home, desktop):
    return (
        f'Доступ к системе включён. Домашняя папка: {home}. Рабочий стол: {desktop}. '
        'Для явно запрошенных системных действий можно использовать абсолютные пути '
        'и команды открытия приложений. Изменения кода проекта делай в текущей рабочей копии.'
    )


class AccessProfile(QComboBox):
    def __init__(self):
        super().__init__()
        for label, value in [('Система', 'system'), ('Проект', 'project'), ('Чтение', 'read')]:
            self.addItem(label, value)
        self.setToolTip('Профиль доступа CLI. Системный режим разрешает действия вне проекта.')

    def isChecked(self):
        return self.currentData() == 'system'

    def setChecked(self, checked):
        self.setCurrentIndex(0 if checked else 1)

    def readonly(self):
        return self.currentData() == 'read'
