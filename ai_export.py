import subprocess
import tempfile
from pathlib import Path


def stage(command, on_process, cwd=None):
    process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
    on_process(process)
    _, error = process.communicate()
    if process.returncode:
        raise RuntimeError(error.decode(errors='replace')[-1200:] or f'Код ошибки {process.returncode}')


def export_ai(source, output, start, end, filters, ffmpeg, ffprobe, model_dir, on_process, on_status, nvidia=True):
    model = model_dir / 'realesrgan-ncnn-vulkan.exe'
    if not model.is_file():
        raise RuntimeError(f'Модель Real-ESRGAN не найдена: {model}. Скачайте официальный пакет по ссылке в README и распакуйте в папку realesrgan рядом с DubCut.exe')
    probe = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate', '-of', 'default=noprint_wrappers=1:nokey=1', source], capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    fps = probe.stdout.strip() or '25'
    with tempfile.TemporaryDirectory(prefix='dubcut_') as folder:
        raw, scaled = Path(folder) / 'raw', Path(folder) / 'scaled'
        raw.mkdir(); scaled.mkdir()
        on_status('Извлечение кадров…')
        command = [ffmpeg, '-v', 'error', '-y', '-ss', str(start), '-i', source, '-t', str(end-start), '-vsync', '0']
        if filters:
            command += ['-vf', filters]
        stage(command + [str(raw / '%08d.png')], on_process)
        if not any(raw.iterdir()):
            raise RuntimeError('Не удалось извлечь кадры')
        on_status('ИИ улучшает кадры…')
        stage([str(model), '-i', str(raw), '-o', str(scaled), '-n', 'realesr-animevideov3', '-s', '2', '-f', 'png'], on_process, str(model_dir))
        on_status('Сборка MP4…')
        codec = ['-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', '18', '-b:v', '0'] if nvidia else ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18']
        stage([ffmpeg, '-v', 'error', '-y', '-framerate', fps, '-i', str(scaled / '%08d.png'), '-ss', str(start), '-t', str(end-start), '-i', source, '-map', '0:v:0', '-map', '1:a:0?'] + codec + ['-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', output], on_process)
