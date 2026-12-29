"""Provider options and reusable, user-selected instructions."""

import json
import subprocess
import tempfile
import os
from cli_paths import executable
from pathlib import Path


SKILLS = {
    'Проверка кода': 'Проверь изменения на ошибки, уязвимости и регрессии. Укажи конкретные файлы и строки.',
    'Тестирование': 'Добавь подходящие тесты для изменённого поведения. Запусти доступные тесты и сообщи результат.',
    'Рефакторинг': 'Сохраняй поведение и публичные интерфейсы. Делай небольшие изменения и проверяй их тестами.',
    'Документация': 'Обнови документацию для изменённого поведения. Используй существующий стиль проекта.',
}
PROFILES = ['По умолчанию', 'Быстро', 'Высокое рассуждение']


def load_skills(data):
    path = data / 'skills.json'
    if path.exists():
        return json.loads(path.read_text(encoding='utf-8'))
    return dict(SKILLS)


def save_skills(data, skills):
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=data)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(skills, stream, ensure_ascii=False, indent=2)
        os.replace(temporary, data / 'skills.json')
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def model_catalog(provider):
    if provider == 'Kiro':
        cli = executable('kiro-cli')
        if not cli:
            return []
        try:
            result = subprocess.run(
                [cli, 'chat', '--list-models', '--format', 'json'],
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=4,
                check=True,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            data = json.loads(result.stdout)
            entries = data if isinstance(data, list) else data.get('models', [])
            return [
                m if isinstance(m, str) else m.get('id', m.get('modelId', ''))
                for m in entries
                if isinstance(m, (str, dict))
                and (isinstance(m, str) or m.get('id') or m.get('modelId'))
            ]
        except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
            return []
    if provider == 'Google':
        return [
            'gemini-helium-low',
            'gemini-helium-high',
            'gemini-helium-xhigh',
            'gemini-4-hydrogen-low',
            'gemini-4-hydrogen-high',
        ]
    try:
        if provider == 'Codex':
            cache = json.loads(
                (Path.home() / '.codex/models_cache.json').read_text(encoding='utf-8')
            )
            return [
                m['slug']
                for m in cache.get('models', [])
                if m.get('slug') and m.get('visibility', 'list') == 'list'
            ]
    except (OSError, ValueError, KeyError):
        pass
    return []


def build_command(provider, base, model, profile):
    cmd = list(base)
    if provider == 'Codex':
        if model:
            cmd[2:2] = ['--model', model]
        if profile in (1, 2):
            cmd[2:2] = ['--effort', 'low' if profile == 1 else 'high']
    elif provider == 'Kiro':
        if model:
            cmd.extend(['--model', model])
        if profile in (1, 2):
            cmd.extend(['--effort', 'low' if profile == 1 else 'high'])
    elif provider == 'Google':
        if model:
            cmd[1:1] = ['--model', model]
        if profile in (1, 2):
            cmd[1:1] = ['--effort', 'low' if profile == 1 else 'high']
    return cmd
