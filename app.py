import json
import shutil
import subprocess
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


PRESETS = {'Исходный размер': None, 'Вертикально 9:16': (1080, 1920), 'Квадрат 1:1': (1080, 1080), 'Горизонтально 16:9': (1920, 1080), 'Reels 4:5': (1080, 1350)}


def executable(name):
    local = Path(__file__).resolve().parent / 'fmpeg' / 'bin' / (name + '.exe')
    return str(local) if local.is_file() else shutil.which(name)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Dub Cut')
        self.geometry('680x340')
        self.source = tk.StringVar()
        self.start = tk.StringVar(value='00:00:00')
        self.end = tk.StringVar(value='00:00:10')
        self.preset = tk.StringVar(value='Исходный размер')
        self.deinterlace = tk.BooleanVar(value=True)
        self.enhance = tk.BooleanVar()
        self.status = tk.StringVar(value='Выберите видео')
        self.process = None
        ttk.Button(self, text='Открыть видео', command=self.open_video).grid(row=0, column=0, padx=12, pady=12)
        ttk.Label(self, textvariable=self.source, wraplength=500).grid(row=0, column=1, columnspan=3, sticky='w')
        for row, label, var in [(1, 'Начало (ЧЧ:ММ:СС)', self.start), (2, 'Конец (ЧЧ:ММ:СС)', self.end)]:
            ttk.Label(self, text=label).grid(row=row, column=0, padx=12, pady=8, sticky='w')
            ttk.Entry(self, textvariable=var, width=16).grid(row=row, column=1, sticky='w')
        ttk.Label(self, text='Формат кадра').grid(row=3, column=0, padx=12, pady=8, sticky='w')
        ttk.Combobox(self, textvariable=self.preset, values=list(PRESETS), state='readonly', width=25).grid(row=3, column=1, sticky='w')
        ttk.Checkbutton(self, text='Деинтерлейс BWDIF', variable=self.deinterlace).grid(row=4, column=0, columnspan=2, sticky='w', padx=12)
        ttk.Checkbutton(self, text='Улучшить разрешение (быстрый upscale)', variable=self.enhance).grid(row=5, column=0, columnspan=3, sticky='w', padx=12)
        ttk.Button(self, text='Предпросмотр', command=self.preview).grid(row=6, column=0, padx=12, pady=18)
        ttk.Button(self, text='Сохранить фрагмент', command=self.export).grid(row=6, column=1)
        ttk.Button(self, text='Отмена', command=self.cancel).grid(row=6, column=2)
        ttk.Label(self, textvariable=self.status).grid(row=7, column=0, columnspan=4, sticky='w', padx=12)
        self.columnconfigure(3, weight=1)

    def open_video(self):
        path = filedialog.askopenfilename(filetypes=[('Видео', '*.mp4 *.mov *.mkv *.avi *.ts *.m2ts'), ('Все файлы', '*.*')])
        if path:
            self.source.set(path)
            if executable('ffprobe'):
                result = subprocess.run([executable('ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', path], capture_output=True, text=True)
                if result.returncode == 0:
                    seconds = int(float(json.loads(result.stdout)['format']['duration']))
                    self.end.set(f'{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}')
            self.status.set('Видео готово')

    def seconds(self, value):
        parts = value.split(':')
        if len(parts) != 3:
            raise ValueError('Укажите время как ЧЧ:ММ:СС')
        h, m, s = map(float, parts)
        if min(h, m, s) < 0 or m >= 60 or s >= 60:
            raise ValueError('Некорректное время')
        return h * 3600 + m * 60 + s

    def filters(self):
        chain = []
        if self.deinterlace.get():
            chain.append('bwdif=mode=send_frame:parity=auto:deint=all')
        size = PRESETS[self.preset.get()]
        if size:
            w, h = size
            chain += [f'scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos', f'crop={w}:{h}']
        elif self.enhance.get():
            chain.append('scale=iw*2:ih*2:flags=lanczos')
        return ','.join(chain)

    def command(self, output):
        if not self.source.get() or not executable('ffmpeg'):
            raise ValueError('Выберите видео и добавьте FFmpeg в fmpeg/bin')
        start, end = self.seconds(self.start.get()), self.seconds(self.end.get())
        if end <= start:
            raise ValueError('Конец должен быть позже начала')
        cmd = [executable('ffmpeg'), '-hide_banner', '-y', '-ss', str(start), '-i', self.source.get(), '-t', str(end-start)]
        if self.filters():
            cmd += ['-vf', self.filters()]
        cmd += ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', output]
        return cmd

    def preview(self):
        if not self.source.get():
            return
        player = executable('ffplay')
        if not player:
            messagebox.showerror('Ошибка', 'Для предпросмотра нужен ffplay в PATH')
            return
        try:
            duration = min(10, self.seconds(self.end.get()) - self.seconds(self.start.get()))
            cmd = [player, '-autoexit', '-ss', str(self.seconds(self.start.get())), '-t', str(duration), '-i', self.source.get()]
            if self.filters():
                cmd += ['-vf', self.filters()]
            subprocess.Popen(cmd)
        except ValueError as exc:
            messagebox.showerror('Ошибка', str(exc))

    def export(self):
        output = filedialog.asksaveasfilename(defaultextension='.mp4', filetypes=[('MP4', '*.mp4')])
        if not output:
            return
        try:
            cmd = self.command(output)
        except ValueError as exc:
            messagebox.showerror('Ошибка', str(exc))
            return
        self.status.set('Экспорт…')
        def run():
            self.process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            _, stderr = self.process.communicate()
            returncode = self.process.returncode
            error = stderr[-1500:]
            self.after(0, lambda: self.status.set('Готово: ' + output if returncode == 0 else 'Ошибка экспорта'))
            if returncode:
                self.after(0, lambda: messagebox.showerror('FFmpeg', error))
        threading.Thread(target=run, daemon=True).start()

    def cancel(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()


if __name__ == '__main__':
    App().mainloop()
