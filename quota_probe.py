"""On-demand quota reads. These never send a model prompt."""

import json
import queue
import re
import subprocess
import threading
import time

FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def codex_limits(path):
    proc = subprocess.Popen(
        [path, 'app-server', '--stdio'],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding='utf-8',
        errors='replace',
        creationflags=FLAGS,
    )
    lines = queue.Queue(maxsize=100)

    def reader():
        try:
            for line in proc.stdout:
                if len(line) <= 1000000:
                    lines.put(line, timeout=1)
        except (OSError, ValueError, queue.Full):
            pass

    threading.Thread(target=reader, daemon=True).start()

    def send(obj):
        proc.stdin.write(json.dumps(obj) + '\n')
        proc.stdin.flush()

    def response(number):
        end = time.monotonic() + 15
        while time.monotonic() < end:
            try:
                item = json.loads(lines.get(timeout=max(0.01, end - time.monotonic())))
            except (queue.Empty, ValueError):
                break
            if item.get('id') == number:
                if 'error' in item:
                    raise ValueError('CLI не предоставил данные.')
                return item.get('result', {})
        raise ValueError('Тайм-аут ответа CLI.')

    try:
        send(
            {
                'id': 1,
                'method': 'initialize',
                'params': {'clientInfo': {'name': 'agregat', 'version': '1.0'}},
            }
        )
        response(1)
        send({'method': 'initialized'})
        send(
            {
                'id': 2,
                'method': 'account/rateLimits/read',
                'params': {'excludeResetCreditDetails': True},
            }
        )
        data = response(2)
        bucket = data.get('rateLimits') or {}
        result = []
        for key in ('primary', 'secondary'):
            window = bucket.get(key)
            if window and isinstance(window.get('usedPercent'), (int, float)):
                minutes = window.get('windowDurationMins')
                result.append(f'{minutes or "?"} мин: использовано {window["usedPercent"]}%')
        return '; '.join(result) or 'Данные недоступны'
    finally:
        proc.kill()
        proc.wait(timeout=5)


def cli_text(path, args):
    result = subprocess.run(
        [path, *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=20,
        creationflags=FLAGS,
    )
    if result.returncode:
        raise ValueError('CLI не предоставил данные. Проверь вход.')
    return result.stdout.strip()[:16000]


def read_limits(provider, path):
    if provider == 'Codex':
        return codex_limits(path)
    if provider == 'Google':
        data = json.loads(cli_text(path, ['usage', '--json']))

        def quota_fields(obj):
            if isinstance(obj, dict):
                return {
                    k: quota_fields(v)
                    for k, v in obj.items()
                    if any(
                        t in k.lower()
                        for t in (
                            'quota',
                            'limit',
                            'usage',
                            'remaining',
                            'reset',
                            'percent',
                            'used',
                            'total',
                            'model',
                        )
                    )
                }
            if isinstance(obj, list):
                return [quota_fields(x) for x in obj[:20]]
            return obj if isinstance(obj, (int, float, bool)) or obj is None else str(obj)[:100]

        return json.dumps(quota_fields(data), ensure_ascii=False, indent=2)[:3000]
    if provider == 'Kiro':
        return (
            re.sub(
                r'\x1b\[[0-9;]*[A-Za-z]', '', cli_text(path, ['chat', '--no-interactive', '/usage'])
            )[:3000]
            or 'Данные недоступны'
        )
    raise ValueError('Неизвестный провайдер')
