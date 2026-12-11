import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ai_export import ai_filters, temp_root, stage
from export_jobs import encode_segment
from media import CREATE_NO_WINDOW


def export_rtx(source, output, interval, filters, ffmpeg, rtx_exe, on_process, on_progress):
    tool = Path(rtx_exe) if rtx_exe else None
    if not tool or not tool.is_file():
        raise RuntimeError('RTX VSR не найден. Укажите sdr2hdr_cli.exe в настройках.')
    start, end = interval
    with tempfile.TemporaryDirectory(prefix='dubcut_rtx_', dir=temp_root(output)) as temporary:
        prepared = str(Path(temporary) / 'prepared.mp4')
        enhanced = str(Path(temporary) / 'enhanced.mp4')
        final = str(Path(temporary) / 'final.mp4')
        command = [ffmpeg, '-hide_banner', '-y', '-ss', str(start), '-i', source, '-t', str(end-start)]
        video_filters = ai_filters(filters)
        if video_filters:
            command += ['-vf', video_filters]
        command += ['-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', '18', '-b:v', '0', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', prepared]
        encode_segment(command, end-start, on_process, lambda fraction, detail: on_progress(30*fraction, 'Подготовка: ' + detail))
        on_progress(30, 'RTX VSR: обработка 2×')
        args = [str(tool), prepared, enhanced, '--vsr', '--scale', '2', '--vsr-quality', '3', '--codec', 'h264', '--backend', 'nvenc', '--no-audio']
        with tempfile.TemporaryFile() as log:
            process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', bufsize=1, creationflags=CREATE_NO_WINDOW, cwd=str(tool.parent))
            on_process(process)
            for line in process.stdout:
                log.write(line.encode(errors='replace'))
                match = re.search(r'(?<!\d)(\d+(?:\.\d+)?)\s*%', line)
                if match:
                    on_progress(30+min(69, float(match.group(1))*.69), 'RTX VSR: ' + match.group(1) + '%')
            process.wait()
            if process.returncode:
                log.seek(0)
                raise RuntimeError(log.read().decode(errors='replace')[-1600:] or f'RTX VSR: код ошибки {process.returncode}')
        if not Path(enhanced).is_file() or not Path(enhanced).stat().st_size:
            raise RuntimeError('RTX VSR завершился без выходного видео')
        on_progress(99, 'RTX VSR: сборка видео со звуком')
        stage([ffmpeg, '-v', 'error', '-y', '-i', enhanced, '-i', prepared, '-map', '0:v:0', '-map', '1:a:0?', '-c', 'copy', '-shortest', '-movflags', '+faststart', final], on_process)
        target = Path(output)
        with tempfile.NamedTemporaryFile(prefix='.dubcut_', suffix='.mp4', dir=target.parent, delete=False) as handle:
            staging = Path(handle.name)
        try:
            shutil.copyfile(final, staging)
            os.replace(staging, target)
        finally:
            staging.unlink(missing_ok=True)
        on_progress(100, 'RTX VSR: готово')
