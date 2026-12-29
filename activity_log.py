"""Local metadata-only activity log. Never records prompts or command output."""

import json
from datetime import datetime, timezone
from pathlib import Path
import threading

_lock = threading.Lock()


def record(data, action, provider='', outcome='', detail=''):
    try:
        folder = Path(data)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = folder / 'activity.jsonl'
        entry = {
            'time': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'action': action,
            'provider': provider,
            'outcome': outcome,
            'detail': detail[:500],
        }
        with _lock:
            if path.exists() and path.stat().st_size > 512_000:
                path.replace(folder / 'activity.previous.jsonl')
            with path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(entry, ensure_ascii=False) + '\n')
    except OSError:
        pass


def recent(data):
    try:
        with (Path(data) / 'activity.jsonl').open(encoding='utf-8') as stream:
            lines = stream.readlines()[-300:]
        return [json.loads(line) for line in lines if line.strip()]
    except (OSError, ValueError):
        return []
