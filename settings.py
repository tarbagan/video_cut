"""Пользовательские настройки Dub Cut в %APPDATA%."""

import json
import os
from pathlib import Path


def settings_path():
    base = Path(os.environ.get('APPDATA') or Path.home())
    return base / 'DubCut' / 'settings.json'


def load(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
