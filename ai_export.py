import subprocess
import tempfile
import time
from pathlib import Path


def stage(command, on_process, cwd=None, watch=None):
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.DEVNULL, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        on_process(process)
        while process.poll() is None:
            if watch:
                watch()
            time.sleep(0.35)
        if process.returncode:
            log.seek(0)
            raise RuntimeError(log.read().decode(errors='replace')[-1200:] or f'Код ошибки {process.returncode}')


def export_ai(source, output, start, end, filters, ffmpeg, ffprobe, model_dir, on_process, on_status, nvidia=True, on_progress=None):
    model = model_dir / 'realesrgan-ncnn-vulkan.exe'
    if not model.is_file():
        raise RuntimeError(f'Модель Real-ESRGAN не найдена: {model}. Скачайте официальный пакет по ссылке в README и распакуйте в папку realesrgan рядом с DubCut.exe')
    probe = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate', '-of', 'default=noprint_wrappers=1:nokey=1', source], capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    fps = probe.stdout.strip() or '25'
    if 'bwdif=mode=send_field' in filters:
        fps = str(eval_fraction(fps) * 2)
    with tempfile.TemporaryDirectory(prefix='dubcut_') as folder:
        raw, scaled = Path(folder) / 'raw', Path(folder) / 'scaled'
        raw.mkdir(); scaled.mkdir()
        on_status('Извлечение кадров…')
        command = [ffmpeg, '-v', 'error', '-y', '-ss', str(start), '-i', source, '-t', str(end-start)]
        if filters:
            command += ['-vf', filters]
        expected = max(1, int((end-start) * float(eval_fraction(fps))))
        stage(command + [str(raw / '%08d.png')], on_process, watch=lambda: on_progress(0.3*min(1, len(list(raw.iterdir()))/expected), f'Извлечение: {len(list(raw.iterdir()))} / {expected} кадров') if on_progress else None)
        if on_progress:
            on_progress(0.3, f'Извлечено {len(list(raw.iterdir()))} кадров')
        if not any(raw.iterdir()):
            raise RuntimeError('Не удалось извлечь кадры')
        on_status('ИИ улучшает кадры…')
        count = len(list(raw.iterdir()))
        stage([str(model), '-i', str(raw), '-o', str(scaled), '-n', 'realesr-animevideov3', '-s', '2', '-f', 'png'], on_process, str(model_dir), watch=lambda: on_progress(0.3+0.55*min(1, len(list(scaled.iterdir()))/count), f'ИИ: {len(list(scaled.iterdir()))} / {count} кадров') if on_progress else None)
        if on_progress:
            on_progress(0.85, f'ИИ обработал {len(list(scaled.iterdir()))} кадров')
        on_status('Сборка MP4…')
        codec = ['-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', '18', '-b:v', '0'] if nvidia else ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18']
        stage([ffmpeg, '-v', 'error', '-y', '-framerate', fps, '-i', str(scaled / '%08d.png'), '-ss', str(start), '-t', str(end-start), '-i', source, '-map', '0:v:0', '-map', '1:a:0?'] + codec + ['-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', output], on_process)
        if on_progress:
            on_progress(1, 'Фрагмент готов')


def eval_fraction(value):
    a, _, b = value.partition('/')
    return float(a) / float(b or 1)
