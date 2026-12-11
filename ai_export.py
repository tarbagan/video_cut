import re
import math
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from media import CREATE_NO_WINDOW


def stage(command, on_process, cwd=None, watch=None):
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.DEVNULL, stderr=log, creationflags=CREATE_NO_WINDOW)
        on_process(process)
        while process.poll() is None:
            if watch:
                watch()
            time.sleep(0.35)
        if process.returncode:
            log.seek(0)
            message = log.read().decode(errors='replace')[-1200:]
            if 'No space left on device' in message:
                raise RuntimeError('Недостаточно места для временных кадров. Освободите место на диске или выберите другой диск для результата.')
            raise RuntimeError(message or f'Код ошибки {process.returncode}')


def eval_fraction(value):
    a, _, b = value.partition('/')
    return float(a) / float(b or 1)


def ai_filters(filters):
    # The neural model doubles dimensions: prepare half-size frames for presets.
    match = re.search(r'scale=(\d+):(\d+):force_original_aspect_ratio=increase:flags=lanczos,crop=(\d+):(\d+)', filters)
    if not match:
        return filters
    w, h = int(match.group(1)), int(match.group(2))
    if (w, h) != (int(match.group(3)), int(match.group(4))):
        return filters
    replacement = f'scale={w//2}:{h//2}:force_original_aspect_ratio=increase:flags=lanczos,crop={w//2}:{h//2}'
    return filters[:match.start()] + replacement + filters[match.end():]


def temp_root(output):
    roots = [Path(tempfile.gettempdir()), Path(output).resolve().parent]
    roots = [p for p in roots if p.is_dir()]
    return max(roots, key=lambda p: shutil.disk_usage(p).free)


def concat_files(ffmpeg, files, output, on_process, folder):
    listing = Path(folder) / 'parts.txt'
    listing.write_text(''.join(f"file '{Path(part).as_posix().replace(chr(39), chr(39)+chr(92)+chr(39)+chr(39))}'\n" for part in files), encoding='utf-8')
    stage([ffmpeg, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(listing), '-c', 'copy', '-movflags', '+faststart', output], on_process)


def export_ai(source, output, start, end, filters, ffmpeg, ffprobe, model_dir, on_process, on_status, nvidia=True, on_progress=None):
    model = model_dir / 'realesrgan-ncnn-vulkan.exe'
    if not model.is_file():
        raise RuntimeError(f'Модель Real-ESRGAN не найдена: {model}')
    for extension in ('bin', 'param'):
        weight = model_dir / 'models' / f'realesr-general-x4v3.{extension}'
        if not weight.is_file():
            raise RuntimeError(f'Не найден файл модели: {weight}')
    probe = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate', '-of', 'default=noprint_wrappers=1:nokey=1', source], capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    try:
        source_fps = eval_fraction(probe.stdout.strip() or '25')
    except (ValueError, ZeroDivisionError):
        source_fps = 25.0
    output_fps = source_fps * (2 if 'bwdif=mode=send_field' in filters else 1)
    total = end-start
    if total <= 0:
        raise RuntimeError('Пустой фрагмент')
    filters = ai_filters(filters)
    with tempfile.TemporaryDirectory(prefix='dubcut_ai_', dir=temp_root(output)) as folder:
        folder = Path(folder)
        parts = []
        chunk_seconds = 1.0
        chunks = max(1, math.ceil(total / chunk_seconds))
        for index in range(chunks):
            offset = index*chunk_seconds
            length = min(chunk_seconds, total-offset)
            raw, scaled = folder/'raw', folder/'scaled'
            raw.mkdir(); scaled.mkdir()
            part = folder/f'part_{index:05}.mp4'
            def report(fraction, detail):
                if on_progress:
                    on_progress((index+fraction)/chunks, f'Часть {index+1}/{chunks}: {detail}')
            on_status(f'Часть {index+1}/{chunks}: извлечение кадров')
            command = [ffmpeg, '-v', 'error', '-y', '-ss', str(start+offset), '-i', source, '-t', str(length)]
            if filters:
                command += ['-vf', filters]
            expected = max(1, int(length*output_fps))
            stage(command + [str(raw/'%08d.png')], on_process, watch=lambda: report(0.3*min(1, (n := len(list(raw.iterdir())))/expected), f'извлечено {n} / {expected} кадров'))
            count = len(list(raw.iterdir()))
            if not count:
                raise RuntimeError('Не удалось извлечь кадры')
            report(0.3, f'извлечено {count} кадров')
            on_status(f'Часть {index+1}/{chunks}: ИИ обработка')
            stage([str(model), '-i', str(raw), '-o', str(scaled), '-n', 'realesr-general-x4v3', '-s', '4', '-f', 'png'], on_process, str(model_dir), watch=lambda: report(0.3+0.55*min(1, (n := len(list(scaled.iterdir())))/count), f'ИИ {n} / {count} кадров'))
            report(0.85, f'ИИ обработал {count} кадров')
            codec = ['-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', '18', '-b:v', '0'] if nvidia else ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18']
            on_status(f'Часть {index+1}/{chunks}: сборка MP4')
            stage([ffmpeg, '-v', 'error', '-y', '-framerate', str(output_fps), '-i', str(scaled/'%08d.png'), '-ss', str(start+offset), '-t', str(length), '-i', source, '-map', '0:v:0', '-map', '1:a:0?', '-vf', 'scale=iw/2:ih/2:flags=lanczos'] + codec + ['-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', str(part)], on_process)
            parts.append(part)
            shutil.rmtree(raw); shutil.rmtree(scaled)
            report(1, 'готово')
        if len(parts) == 1:
            shutil.move(parts[0], output)
        else:
            on_status('Склейка частей…')
            concat_files(ffmpeg, parts, output, on_process, folder)
        if on_progress:
            on_progress(1, 'Фрагмент готов')
