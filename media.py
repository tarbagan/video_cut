"""Общие помощники: поиск бинарников FFmpeg, проба видео и форматирование времени."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def app_dir():
    """Папка рядом с EXE (или с исходниками)."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def bundled_dir():
    """Папка временной распаковки PyInstaller."""
    return Path(getattr(sys, '_MEIPASS', app_dir()))


def executable(name):
    """Путь к ffmpeg/ffprobe/ffplay: сначала fmpeg/bin рядом с программой, затем PATH."""
    local = app_dir() / 'fmpeg' / 'bin' / (name + '.exe')
    return str(local) if local.is_file() else shutil.which(name)


def stamp(seconds):
    """Секунды -> ЧЧ:ММ:СС.ммм."""
    seconds = max(0.0, float(seconds or 0))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f'{int(h):02}:{int(m):02}:{s:06.3f}'


def parse_time(value):
    """ЧЧ:ММ:СС[.ммм] -> секунды."""
    parts = str(value).strip().split(':')
    if len(parts) != 3:
        raise ValueError('Время нужно указать как ЧЧ:ММ:СС')
    try:
        h, m, s = (float(part) for part in parts)
    except ValueError:
        raise ValueError('Некорректное время') from None
    if min(h, m, s) < 0 or m >= 60 or s >= 60:
        raise ValueError('Некорректное время')
    return h * 3600 + m * 60 + s


def probe_video(path, ffprobe):
    """Длительность, размеры и fps первого видеопотока."""
    result = subprocess.run(
        [ffprobe, '-v', 'error', '-show_entries',
         'format=duration:stream=width,height,r_frame_rate,duration',
         '-of', 'json', str(path)],
        capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-1000:] or 'ffprobe завершился с ошибкой')
    try:
        data = json.loads(result.stdout or '{}')
    except ValueError:
        raise RuntimeError('Не удалось разобрать ответ ffprobe') from None
    video = next((stream for stream in data.get('streams', []) if stream.get('width')), {})
    duration = data.get('format', {}).get('duration') or video.get('duration') or 0
    try:
        duration = float(duration)
    except (TypeError, ValueError):
        duration = 0.0
    try:
        num, den = str(video.get('r_frame_rate', '25/1')).split('/')
        fps = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        fps = 25.0
    if fps <= 0:
        fps = 25.0
    return {
        'duration': max(0.0, duration),
        'width': int(video.get('width') or 0),
        'height': int(video.get('height') or 0),
        'fps': fps,
    }
