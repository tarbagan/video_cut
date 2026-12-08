import io
import json
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk

PRESETS = {'Оригинал': None, 'Вертикальное 9:16 · 1080×1920': (1080, 1920), 'Пост 4:5 · 1080×1350': (1080, 1350), 'Квадрат 1:1 · 1080×1080': (1080, 1080), 'Широкое 16:9 · 1920×1080': (1920, 1080)}
BG, PANEL, INK, MUTED, ACCENT = '#11151d', '#1b2230', '#edf2fa', '#99a8bd', '#43b6e8'

def executable(name):
    base = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
    local = base / 'fmpeg' / 'bin' / (name + '.exe')
    return str(local) if local.is_file() else shutil.which(name)

def stamp(seconds):
    seconds = max(0, int(seconds))
    return f'{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02}'

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Dub Cut — видеоредактор')
        self.geometry('1180x760')
        self.minsize(900, 650)
        self.configure(bg=BG)
        self.source = tk.StringVar()
        self.start = tk.StringVar(value='00:00:00')
        self.end = tk.StringVar(value='00:00:10')
        self.preset = tk.StringVar(value='Оригинал')
        self.deinterlace = tk.BooleanVar(value=True)
        self.upscale = tk.BooleanVar()
        self.status = tk.StringVar(value='Откройте видео, чтобы начать')
        self.info = tk.StringVar(value='Нет открытого файла')
        self.position = tk.DoubleVar()
        self.duration = 0
        self.process = None
        self.frame_image = None
        self.preview_token = 0
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('TFrame', background=BG)
        style.configure('TLabel', background=BG, foreground=INK, font=('Segoe UI', 10))
        style.configure('Muted.TLabel', background=BG, foreground=MUTED)
        style.configure('Title.TLabel', background=BG, foreground=INK, font=('Segoe UI Semibold', 19))
        style.configure('TButton', padding=(12, 9), font=('Segoe UI', 10))
        style.configure('Accent.TButton', background=ACCENT, foreground='#07131c')
        style.map('Accent.TButton', background=[('active', '#73d0f4')])
        style.configure('TEntry', padding=7)
        style.configure('TCombobox', padding=6)
        style.configure('TCheckbutton', background=BG, foreground=INK, font=('Segoe UI', 10))
        style.configure('Horizontal.TScale', background=BG)
        self.build()

    def build(self):
        header = ttk.Frame(self)
        header.pack(fill='x', padx=24, pady=(20, 14))
        ttk.Label(header, text='DUB CUT', style='Title.TLabel').pack(side='left')
        ttk.Button(header, text='Открыть видео', command=self.open_video).pack(side='right')
        ttk.Label(self, textvariable=self.info, style='Muted.TLabel').pack(anchor='w', padx=24, pady=(0, 12))
        body = ttk.Frame(self)
        body.pack(fill='both', expand=True, padx=24)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky='nsew', padx=(0, 22))
        self.canvas = tk.Canvas(left, bg='#090c12', highlightthickness=0, height=400)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.create_text(330, 200, text='Откройте видео для предпросмотра', fill=MUTED, font=('Segoe UI', 15), tags='placeholder')
        controls = ttk.Frame(left)
        controls.pack(fill='x', pady=(14, 0))
        ttk.Button(controls, text='◀  −1 кадр', command=lambda: self.step(-1)).pack(side='left')
        ttk.Button(controls, text='+1 кадр  ▶', command=lambda: self.step(1)).pack(side='left', padx=8)
        ttk.Button(controls, text='▶  Смотреть фрагмент', command=self.preview).pack(side='right')
        self.slider = ttk.Scale(left, from_=0, to=1, variable=self.position, command=self.scrub)
        self.slider.pack(fill='x', pady=(18, 0))
        marks = ttk.Frame(left)
        marks.pack(fill='x', pady=8)
        self.now_label = ttk.Label(marks, text='00:00:00', style='Muted.TLabel')
        self.now_label.pack(side='left')
        self.total_label = ttk.Label(marks, text='00:00:00', style='Muted.TLabel')
        self.total_label.pack(side='right')
        sidebar = ttk.Frame(body)
        sidebar.grid(row=0, column=1, sticky='nsew')
        ttk.Label(sidebar, text='ФРАГМЕНТ', style='Title.TLabel').pack(anchor='w', pady=(0, 14))
        for label, variable in [('Начало', self.start), ('Конец', self.end)]:
            ttk.Label(sidebar, text=label).pack(anchor='w', pady=(5, 3))
            ttk.Entry(sidebar, textvariable=variable).pack(fill='x')
        row = ttk.Frame(sidebar)
        row.pack(fill='x', pady=(8, 24))
        ttk.Button(row, text='Начало ← кадр', command=lambda: self.mark(self.start)).pack(side='left')
        ttk.Button(row, text='Конец ← кадр', command=lambda: self.mark(self.end)).pack(side='right')
        ttk.Label(sidebar, text='ФОРМАТ КАДРА', style='Title.TLabel').pack(anchor='w', pady=(0, 12))
        ttk.Combobox(sidebar, textvariable=self.preset, values=list(PRESETS), state='readonly').pack(fill='x')
        ttk.Checkbutton(sidebar, text='Деинтерлейс BWDIF', variable=self.deinterlace).pack(anchor='w', pady=(20, 4))
        ttk.Checkbutton(sidebar, text='Увеличить разрешение · Lanczos', variable=self.upscale).pack(anchor='w')
        ttk.Label(sidebar, text='Кодек H.264 · качество CRF 18 · MP4', style='Muted.TLabel').pack(anchor='w', pady=(20, 0))
        footer = ttk.Frame(self)
        footer.pack(fill='x', padx=24, pady=20)
        ttk.Label(footer, textvariable=self.status, style='Muted.TLabel').pack(side='left')
        ttk.Button(footer, text='Отменить экспорт', command=self.cancel).pack(side='right', padx=(8, 0))
        ttk.Button(footer, text='Сохранить фрагмент', style='Accent.TButton', command=self.export).pack(side='right')

    def open_video(self):
        path = filedialog.askopenfilename(filetypes=[('Видео', '*.mp4 *.mov *.mkv *.avi *.ts *.m2ts *.mpg *.mpeg'), ('Все файлы', '*.*')])
        if not path:
            return
        self.source.set(path)
        probe = executable('ffprobe')
        if not probe:
            messagebox.showerror('FFmpeg', 'Не найден fmpeg/bin/ffprobe.exe')
            return
        result = subprocess.run([probe, '-v', 'error', '-show_entries', 'format=duration:stream=width,height,r_frame_rate', '-of', 'json', path], capture_output=True, text=True)
        if result.returncode:
            messagebox.showerror('Видео', result.stderr[-1000:])
            return
        data = json.loads(result.stdout)
        self.duration = float(data['format']['duration'])
        video = next((s for s in data['streams'] if 'width' in s), {})
        self.info.set(f'{Path(path).name}    ·    {video.get("width", "?")}×{video.get("height", "?")}    ·    {stamp(self.duration)}')
        self.start.set('00:00:00')
        self.end.set(stamp(self.duration))
        self.slider.configure(to=self.duration)
        self.total_label.configure(text=stamp(self.duration))
        self.position.set(0)
        self.show_frame(0)
        self.status.set('Видео готово')

    def seconds(self, value):
        parts = value.split(':')
        if len(parts) != 3:
            raise ValueError('Время нужно указать как ЧЧ:ММ:СС')
        h, m, s = map(float, parts)
        if min(h, m, s) < 0 or m >= 60 or s >= 60:
            raise ValueError('Некорректное время')
        return h*3600 + m*60 + s

    def scrub(self, value):
        self.now_label.configure(text=stamp(float(value)))
        self.preview_token += 1
        token = self.preview_token
        self.after(180, lambda: self.show_frame(float(value)) if token == self.preview_token else None)

    def show_frame(self, position):
        if not self.source.get() or not executable('ffmpeg'):
            return
        token = self.preview_token
        path = self.source.get()
        def load():
            cmd = [executable('ffmpeg'), '-v', 'error', '-ss', str(position), '-i', path, '-frames:v', '1', '-vf', 'scale=960:540:force_original_aspect_ratio=decrease', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-']
            result = subprocess.run(cmd, capture_output=True)
            if result.returncode == 0 and result.stdout:
                try:
                    image = Image.open(io.BytesIO(result.stdout)).copy()
                    self.after(0, lambda: self.paint(image) if token == self.preview_token else None)
                except Exception:
                    pass
        threading.Thread(target=load, daemon=True).start()

    def paint(self, image):
        self.canvas.delete('all')
        width, height = max(self.canvas.winfo_width(), 2), max(self.canvas.winfo_height(), 2)
        image.thumbnail((width, height))
        self.frame_image = ImageTk.PhotoImage(image)
        self.canvas.create_image(width//2, height//2, image=self.frame_image)

    def step(self, direction):
        self.position.set(max(0, min(self.duration, self.position.get() + direction/25)))
        self.scrub(self.position.get())

    def mark(self, variable):
        variable.set(stamp(self.position.get()))

    def filters(self):
        chain = []
        if self.deinterlace.get():
            chain.append('bwdif=mode=send_frame:parity=auto:deint=all')
        size = PRESETS[self.preset.get()]
        if size:
            w, h = size
            chain += [f'scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos', f'crop={w}:{h}']
        elif self.upscale.get():
            chain.append('scale=iw*2:ih*2:flags=lanczos')
        return ','.join(chain)

    def command(self, output):
        if not self.source.get() or not executable('ffmpeg'):
            raise ValueError('Откройте видео и проверьте FFmpeg')
        start, end = self.seconds(self.start.get()), self.seconds(self.end.get())
        if end <= start or end > self.duration + 1:
            raise ValueError('Проверьте начало и конец фрагмента')
        cmd = [executable('ffmpeg'), '-hide_banner', '-y', '-ss', str(start), '-i', self.source.get(), '-t', str(end-start)]
        if self.filters():
            cmd += ['-vf', self.filters()]
        return cmd + ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', output]

    def preview(self):
        try:
            self.command('preview.mp4')
            player = executable('ffplay')
            if not player:
                raise ValueError('Не найден ffplay')
            duration = min(15, self.seconds(self.end.get())-self.seconds(self.start.get()))
            cmd = [player, '-autoexit', '-ss', str(self.seconds(self.start.get())), '-t', str(duration), '-i', self.source.get()]
            if self.filters():
                cmd += ['-vf', self.filters()]
            subprocess.Popen(cmd)
        except ValueError as exc:
            messagebox.showerror('Предпросмотр', str(exc))

    def export(self):
        if not self.source.get():
            messagebox.showinfo('Видео', 'Сначала откройте видео')
            return
        output = filedialog.asksaveasfilename(defaultextension='.mp4', filetypes=[('MP4', '*.mp4')])
        if not output:
            return
        try:
            cmd = self.command(output)
        except ValueError as exc:
            messagebox.showerror('Экспорт', str(exc))
            return
        self.status.set('Экспорт выполняется…')
        def run():
            self.process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            _, stderr = self.process.communicate()
            code = self.process.returncode
            self.after(0, lambda: self.status.set('Готово: ' + output if code == 0 else 'Экспорт остановлен или завершился с ошибкой'))
            if code and code != -15:
                self.after(0, lambda: messagebox.showerror('FFmpeg', stderr[-1500:]))
        threading.Thread(target=run, daemon=True).start()

    def cancel(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()

if __name__ == '__main__':
    App().mainloop()
