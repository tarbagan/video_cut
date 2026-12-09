import subprocess
import tempfile
from pathlib import Path

from ai_export import export_ai


def encode_segment(command, duration, on_process, on_progress):
    command = command[:-1] + ['-progress', 'pipe:1', '-nostats', command[-1]]
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        on_process(process)
        frame = 0
        elapsed = 0.0
        for line in process.stdout:
            key, _, value = line.strip().partition('=')
            if key == 'frame':
                try:
                    frame = int(value)
                except ValueError:
                    pass
            if key == 'out_time_us':
                try:
                    elapsed = max(elapsed, int(value) / 1_000_000)
                except ValueError:
                    continue
                on_progress(min(0.99, elapsed/max(duration, 0.001)), f'Кадр {frame} · {elapsed:.1f} / {duration:.1f} с')
        process.wait()
        if process.returncode:
            log.seek(0)
            raise RuntimeError(log.read().decode(errors='replace')[-1200:] or f'FFmpeg: {process.returncode}')


def export_segments(intervals, output, make_command, ai, source, filters, ffmpeg, ffprobe, model_dir, nvidia, on_process, on_progress):
    with tempfile.TemporaryDirectory(prefix='dubcut_join_') as folder:
        parts = []
        for index, (start, end) in enumerate(intervals):
            part = str(Path(folder) / f'part_{index:03}.mp4') if len(intervals) > 1 else output
            label = f'Фрагмент {index+1}/{len(intervals)}'
            ceiling = 95 if len(intervals) > 1 else 100
            report = lambda fraction, detail, i=index, title=label: on_progress(ceiling*(i+fraction)/len(intervals), f'{title}: {detail}')
            if ai:
                export_ai(source, part, start, end, filters, ffmpeg, ffprobe, model_dir, on_process, lambda _text: None, nvidia, report)
            else:
                encode_segment(make_command(part, (start, end)), end-start, on_process, report)
            parts.append(part)
            report(1, 'готов')
        if len(parts) == 1:
            return
        on_progress(97, 'Склейка фрагментов…')
        listing = Path(folder) / 'parts.txt'
        listing.write_text(''.join(f"file '{Path(part).as_posix().replace(chr(39), chr(39)+chr(92)+chr(39)+chr(39))}'\n" for part in parts), encoding='utf-8')
        with tempfile.TemporaryFile() as log:
            process = subprocess.Popen([ffmpeg, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(listing), '-c', 'copy', '-movflags', '+faststart', output], stdout=subprocess.DEVNULL, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
            on_process(process)
            process.wait()
            if process.returncode:
                log.seek(0)
                raise RuntimeError(log.read().decode(errors='replace')[-1200:])
