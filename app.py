import io
import subprocess
import time
import threading
import tkinter as tk
from collections import OrderedDict
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

import settings as user_settings
from filters import PARITY_OPTIONS, PRESETS, build_filters, picture_filters
from media import app_dir, bundled_dir, executable, parse_time, probe_video, stamp

BG, PANEL, INK, MUTED, ACCENT = '#11151d', '#1b2230', '#edf2fa', '#99a8bd', '#43b6e8'
FONT = 'Segoe UI'
AI_MODES = ('Без ИИ', 'SRVGGNetCompact 2×', 'NVIDIA RTX VSR 2×')
THUMB_CACHE_LIMIT = 160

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
        self.field_order = tk.StringVar(value='Авто')
        self.ai_mode = tk.StringVar(value='Без ИИ')
        self.nvidia = tk.BooleanVar(value=True)
        self.sharpness = tk.DoubleVar(value=0)
        self.contrast = tk.DoubleVar(value=1)
        self.saturation = tk.DoubleVar(value=1)
        self.settings_file = user_settings.settings_path()
        saved_settings = user_settings.load(self.settings_file)
        saved_model = saved_settings.get('model_dir', '')
        if not saved_model:
            for candidate in (app_dir() / 'realesrgan', bundled_dir() / 'realesrgan'):
                if (candidate / 'realesrgan-ncnn-vulkan.exe').is_file():
                    saved_model = str(candidate)
                    break
        self.model_dir = tk.StringVar(value=saved_model)
        self.rtx_exe = tk.StringVar(value=saved_settings.get('rtx_exe', ''))
        if not self.rtx_exe.get():
            base = app_dir()
            candidate = base / 'rtx_vsr' / 'sdr2hdr_cli.exe'
            if not candidate.is_file():
                candidate = base / 'rtx_vsr' / 'runtime' / 'sdr2hdr_cli.exe'
            if candidate.is_file():
                self.rtx_exe.set(str(candidate))
        if saved_settings.get('ai_mode') in AI_MODES:
            self.ai_mode.set(saved_settings['ai_mode'])
        elif saved_settings.get('upscale') is True:
            self.ai_mode.set('SRVGGNetCompact 2×')
        if saved_settings.get('preset') in PRESETS:
            self.preset.set(saved_settings['preset'])
        if saved_settings.get('field_order') in PARITY_OPTIONS:
            self.field_order.set(saved_settings['field_order'])
        for key, variable in [('deinterlace', self.deinterlace), ('nvidia', self.nvidia)]:
            if isinstance(saved_settings.get(key), bool):
                variable.set(saved_settings[key])
        for key, variable, low, high in [('sharpness', self.sharpness, 0, 1.5), ('contrast', self.contrast, .5, 1.5), ('saturation', self.saturation, 0, 2)]:
            if isinstance(saved_settings.get(key), (int, float)):
                variable.set(max(low, min(high, saved_settings[key])))
        self.status = tk.StringVar(value='Откройте видео, чтобы начать')
        self.info = tk.StringVar(value='Нет открытого файла')
        self.position = tk.DoubleVar()
        self.duration = 0
        self.fps = 25.0
        self.video_width = 0
        self.video_height = 0
        self.crop_rect = None
        self.crop_mode = False
        self.crop_ready = False
        self.crop_origin = None
        self.preview_bounds = None
        self.zoom = tk.DoubleVar(value=1)
        if isinstance(saved_settings.get('zoom'), (int, float)):
            self.zoom.set(max(1, min(100, saved_settings['zoom'])))
        self.process = None
        self.frame_image = None
        self.preview_token = 0
        self.playing = False
        self.busy = False
        self.cancelled = False
        self.drag_marker = None
        self.play_process = None
        self.audio_process = None
        self.frame_process = None
        self.thumb_cache = OrderedDict()
        self.thumb_images = []
        self.thumb_token = 0
        self.filmstrip_view = None
        self.filter_labels = {}
        self.configure_styles()
        self.build()
        self.protocol('WM_DELETE_WINDOW', self.close_app)

    def configure_styles(self):
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('.', background=BG, foreground=INK, font=(FONT, 10))
        style.configure('TFrame', background=BG)
        style.configure('Card.TFrame', background=PANEL)
        style.configure('TLabel', background=BG, foreground=INK, font=(FONT, 10))
        style.configure('Muted.TLabel', background=BG, foreground=MUTED)
        style.configure('Card.TLabel', background=PANEL, foreground=INK)
        style.configure('CardMuted.TLabel', background=PANEL, foreground=MUTED)
        style.configure('Title.TLabel', background=BG, foreground=INK, font=(FONT + ' Semibold', 19))
        style.configure('CardSection.TLabel', background=PANEL, foreground='#7cc7ea', font=(FONT + ' Semibold', 9))
        style.configure('TButton', background='#222e40', foreground=INK, padding=(12, 8), borderwidth=0, focuscolor='#222e40', font=(FONT, 10))
        style.map('TButton', background=[('active', '#2d3c52'), ('pressed', '#1a2433'), ('disabled', '#1a2230')], foreground=[('disabled', '#5b6879')])
        style.configure('Card.TButton', background='#26334a', foreground=INK, padding=(10, 7), borderwidth=0, focuscolor='#26334a', font=(FONT, 10))
        style.map('Card.TButton', background=[('active', '#31415c'), ('pressed', '#1f293b'), ('disabled', '#1d2534')], foreground=[('disabled', '#5b6879')])
        style.configure('Accent.TButton', background=ACCENT, foreground='#07131c', borderwidth=0, focuscolor=ACCENT, padding=(16, 10), font=(FONT + ' Semibold', 10))
        style.map('Accent.TButton', background=[('disabled', '#2c5064'), ('pressed', '#2f9fd0'), ('active', '#73d0f4')], foreground=[('disabled', '#8aa1b1')])
        style.configure('TEntry', padding=7, fieldbackground='#0f151f', foreground=INK, insertcolor=INK)
        style.configure('TCombobox', padding=6, fieldbackground='#0f151f', background=PANEL, foreground=INK, arrowcolor=MUTED)
        style.map('TCombobox', fieldbackground=[('readonly', '#0f151f')], foreground=[('readonly', INK)], selectbackground=[('readonly', '#0f151f')], selectforeground=[('readonly', INK)])
        style.configure('TCheckbutton', background=BG, foreground=INK, font=(FONT, 10))
        style.map('TCheckbutton', background=[('active', BG)])
        style.configure('Card.TCheckbutton', background=PANEL, foreground=INK, font=(FONT, 10))
        style.map('Card.TCheckbutton', background=[('active', PANEL)])
        style.configure('Horizontal.TScale', background=BG, troughcolor='#283243')
        style.configure('Card.Horizontal.TScale', background=PANEL, troughcolor='#283243')
        style.configure('Horizontal.TProgressbar', background=ACCENT, troughcolor='#202a3a', borderwidth=0)
        style.configure('Vertical.TScrollbar', background=PANEL, troughcolor=BG, arrowcolor=MUTED, borderwidth=0)

    def build(self):
        header = ttk.Frame(self)
        header.pack(fill='x', padx=24, pady=(18, 8))
        ttk.Label(header, text='DUB CUT', style='Title.TLabel').pack(side='left')
        ttk.Label(header, text='нарезка · фильтры · апскейл', style='Muted.TLabel').pack(side='left', padx=14, pady=(7, 0))
        self.open_button = ttk.Button(header, text='Открыть видео', command=self.open_video)
        self.open_button.pack(side='right')
        ttk.Label(self, textvariable=self.info, style='Muted.TLabel').pack(anchor='w', padx=24, pady=(0, 12))
        body = ttk.Frame(self)
        body.pack(fill='both', expand=True, padx=24)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=1, minsize=310)
        body.rowconfigure(0, weight=1)
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky='nsew', padx=(0, 22))
        preview_border = tk.Frame(left, bg='#243044')
        preview_border.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(preview_border, bg='#090c12', highlightthickness=0, height=400)
        self.canvas.pack(fill='both', expand=True, padx=1, pady=1)
        self.canvas.bind('<Button-1>', self.crop_down)
        self.canvas.bind('<B1-Motion>', self.crop_drag)
        self.canvas.bind('<ButtonRelease-1>', self.crop_up)
        self.canvas.bind('<Configure>', self.on_canvas_resize)
        self.placeholder = self.canvas.create_text(10, 10, text='Откройте видео для предпросмотра', fill=MUTED, font=(FONT, 15), tags='placeholder')
        controls = ttk.Frame(left)
        controls.pack(fill='x', pady=(12, 0))
        ttk.Button(controls, text='Выделить crop', command=self.begin_crop).pack(side='left')
        ttk.Button(controls, text='Сбросить crop', command=self.reset_crop).pack(side='left', padx=6)
        self.play_button = ttk.Button(controls, text='▶  Воспроизвести', width=17, command=self.preview)
        self.play_button.pack(side='right')
        ttk.Button(controls, text='Копировать время', command=self.copy_playhead_time).pack(side='right', padx=6)
        self.crop_label = ttk.Label(left, text='Crop: весь кадр', style='Muted.TLabel')
        self.crop_label.pack(anchor='w', pady=(6, 0))
        slider_area = ttk.Frame(left)
        slider_area.pack(fill='x', pady=(30, 0))
        self.slider = ttk.Scale(slider_area, from_=0, to=1, variable=self.position, command=self.scrub)
        self.slider.pack(fill='x')
        self.position_label = tk.Label(slider_area, text=stamp(0), bg=ACCENT, fg=BG, padx=7, pady=3, font=(FONT + ' Semibold', 9))
        self.slider.bind('<Configure>', lambda _event: self.update_position_label())
        self.slider.bind('<Button-3>', self.show_slider_menu)
        self.slider.bind('<MouseWheel>', self.wheel_seek)
        self.after_idle(self.update_position_label)
        self.filmstrip = tk.Canvas(left, height=96, bg='#0b1018', highlightthickness=0, cursor='hand2')
        self.filmstrip.pack(fill='x', pady=(10, 0))
        self.filmstrip.bind('<Configure>', lambda _event: self.draw_filmstrip())
        self.filmstrip.bind('<Button-1>', self.filmstrip_seek)
        self.filmstrip.bind('<B1-Motion>', self.filmstrip_seek)
        self.filmstrip.bind('<ButtonRelease-1>', lambda _event: self.show_frame(self.position.get()))
        self.filmstrip.bind('<MouseWheel>', self.wheel_seek)
        self.timeline = tk.Canvas(left, height=38, bg=BG, highlightthickness=0, cursor='hand2')
        self.timeline.pack(fill='x', pady=(4, 0))
        self.timeline.bind('<Configure>', lambda _event: self.draw_timeline())
        self.timeline.bind('<Button-1>', self.timeline_down)
        self.timeline.bind('<B1-Motion>', self.timeline_drag)
        self.timeline.bind('<ButtonRelease-1>', lambda _event: setattr(self, 'drag_marker', None))
        self.timeline.bind('<Button-3>', self.show_timeline_menu)
        self.timeline.bind('<MouseWheel>', self.wheel_seek)
        zoom_row = ttk.Frame(left)
        zoom_row.pack(fill='x', pady=(4, 0))
        ttk.Label(zoom_row, text='Масштаб шкалы', style='Muted.TLabel').pack(side='left')
        ttk.Scale(zoom_row, from_=1, to=100, variable=self.zoom, command=lambda _value: (self.draw_timeline(), self.draw_filmstrip())).pack(side='left', fill='x', expand=True, padx=10)
        self.split_button = ttk.Button(zoom_row, text='✂  Разрезать', command=self.split_menu)
        self.split_button.pack(side='right')
        marks = ttk.Frame(left)
        marks.pack(fill='x', pady=(6, 0))
        self.now_label = ttk.Label(marks, text='00:00:00', style='Muted.TLabel')
        self.now_label.pack(side='left')
        self.total_label = ttk.Label(marks, text='00:00:00', style='Muted.TLabel')
        self.total_label.pack(side='right')

        sidebar_area = ttk.Frame(body)
        sidebar_area.grid(row=0, column=1, sticky='nsew')
        sidebar_canvas = tk.Canvas(sidebar_area, bg=BG, highlightthickness=0)
        sidebar_scroll = ttk.Scrollbar(sidebar_area, orient='vertical', command=sidebar_canvas.yview)
        sidebar_canvas.configure(yscrollcommand=sidebar_scroll.set)
        sidebar_scroll.pack(side='right', fill='y')
        sidebar_canvas.pack(side='left', fill='both', expand=True)
        sidebar = ttk.Frame(sidebar_canvas)
        sidebar_window = sidebar_canvas.create_window(0, 0, window=sidebar, anchor='nw')
        sidebar.bind('<Configure>', lambda _event: sidebar_canvas.configure(scrollregion=sidebar_canvas.bbox('all')))
        sidebar_canvas.bind('<Configure>', lambda event: sidebar_canvas.itemconfigure(sidebar_window, width=event.width))
        sidebar_canvas.bind('<MouseWheel>', lambda event: sidebar_canvas.yview_scroll(-int(event.delta / 120), 'units'))

        interval_card = self.card(sidebar, 'ФРАГМЕНТ')
        for label, variable in [('Начало', self.start), ('Конец', self.end)]:
            ttk.Label(interval_card, text=label, style='CardMuted.TLabel').pack(anchor='w', pady=(6, 3))
            entry = ttk.Entry(interval_card, textvariable=variable)
            entry.pack(fill='x')
            entry.bind('<Button-3>', lambda event, widget=entry: self.show_entry_menu(event, widget))
            entry.bind('<Control-a>', lambda _event, widget=entry: (widget.select_range(0, tk.END), 'break')[1])
            entry.bind('<Return>', lambda _event, variable=variable: self.goto_marker(variable))
        row = ttk.Frame(interval_card, style='Card.TFrame')
        row.pack(fill='x', pady=(10, 0))
        ttk.Button(row, text='A ← кадр', style='Card.TButton', command=lambda: self.mark(self.start)).pack(side='left')
        ttk.Button(row, text='B ← кадр', style='Card.TButton', command=lambda: self.mark(self.end)).pack(side='right')

        format_card = self.card(sidebar, 'ФОРМАТ КАДРА')
        ttk.Combobox(format_card, textvariable=self.preset, values=list(PRESETS), state='readonly').pack(fill='x', pady=(6, 0))
        ttk.Checkbutton(format_card, text='Деинтерлейс BWDIF', variable=self.deinterlace, style='Card.TCheckbutton').pack(anchor='w', pady=(12, 0))
        ttk.Label(format_card, text='Порядок полей', style='CardMuted.TLabel').pack(anchor='w', pady=(8, 3))
        ttk.Combobox(format_card, textvariable=self.field_order, values=PARITY_OPTIONS, state='readonly').pack(fill='x')

        filter_card = self.card(sidebar, 'ФИЛЬТРЫ · ПРЕДПРОСМОТР')
        for key, label, variable, low, high, fmt in [
            ('sharpness', 'Резкость', self.sharpness, 0, 1.5, '{:.2f}'),
            ('contrast', 'Контраст', self.contrast, .5, 1.5, '{:.2f}'),
            ('saturation', 'Насыщенность', self.saturation, 0, 2, '{:.2f}'),
        ]:
            row = ttk.Frame(filter_card, style='Card.TFrame')
            row.pack(fill='x', pady=(8, 0))
            ttk.Label(row, text=label, style='CardMuted.TLabel').pack(side='left')
            value_label = ttk.Label(row, text=fmt.format(variable.get()), style='Card.TLabel')
            value_label.pack(side='right')
            self.filter_labels[key] = (value_label, fmt)
            ttk.Scale(filter_card, from_=low, to=high, variable=variable, style='Card.Horizontal.TScale', command=self.filter_changed).pack(fill='x', pady=(2, 2))
        ttk.Button(filter_card, text='Сбросить фильтры', style='Card.TButton', command=self.reset_filters).pack(anchor='w', pady=(10, 0))

        upscale_card = self.card(sidebar, 'УЛУЧШЕНИЕ 2×')
        ttk.Combobox(upscale_card, textvariable=self.ai_mode, values=list(AI_MODES), state='readonly').pack(fill='x', pady=(6, 8))
        ttk.Button(upscale_card, text='Папка модели…', style='Card.TButton', command=self.choose_model).pack(fill='x')
        ttk.Label(upscale_card, textvariable=self.model_dir, style='CardMuted.TLabel', wraplength=240).pack(anchor='w', pady=(4, 8))
        ttk.Button(upscale_card, text='RTX VSR: выбрать EXE…', style='Card.TButton', command=self.choose_rtx).pack(fill='x')
        ttk.Label(upscale_card, textvariable=self.rtx_exe, style='CardMuted.TLabel', wraplength=240).pack(anchor='w', pady=(4, 8))
        ttk.Checkbutton(upscale_card, text='NVIDIA GPU · быстрый экспорт', variable=self.nvidia, style='Card.TCheckbutton').pack(anchor='w')
        ttk.Label(upscale_card, text='H.264 · MP4 · NVENC или x264', style='CardMuted.TLabel').pack(anchor='w', pady=(8, 0))

        ttk.Button(sidebar, text='Сохранить настройки', command=self.save_settings).pack(fill='x', pady=(0, 6))

        footer = ttk.Frame(self)
        footer.pack(fill='x', padx=24, pady=(12, 18))
        ttk.Label(footer, textvariable=self.status, style='Muted.TLabel', anchor='w').pack(side='left', fill='x', expand=True)
        self.progress = ttk.Progressbar(footer, length=180, mode='determinate')
        self.progress.pack(side='left', padx=16)
        self.cancel_button = ttk.Button(footer, text='Отменить', command=self.cancel, state='disabled')
        self.cancel_button.pack(side='right', padx=(8, 0))
        self.export_button = ttk.Button(footer, text='Сохранить фрагмент', style='Accent.TButton', command=self.export)
        self.export_button.pack(side='right')
        self.bind('<Left>', lambda _event: self.on_arrow(-1))
        self.bind('<Right>', lambda _event: self.on_arrow(1))
        self.bind('<space>', self.toggle_play)
        self.bind('<Control-s>', lambda _event: self.export())
        self.bind('<Escape>', lambda _event: self.cancel() if self.busy else None)

    def card(self, parent, title):
        frame = ttk.Frame(parent, style='Card.TFrame', padding=(14, 12))
        frame.pack(fill='x', pady=(0, 10))
        ttk.Label(frame, text=title, style='CardSection.TLabel').pack(anchor='w', pady=(0, 2))
        return frame

    def on_canvas_resize(self, _event=None):
        if self.frame_image:
            return
        x, y = self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2
        if self.canvas.find_withtag('placeholder'):
            self.canvas.coords(self.placeholder, x, y)
        else:
            self.placeholder = self.canvas.create_text(
                x, y, text='Откройте видео для предпросмотра', fill=MUTED, font=(FONT, 15), tags='placeholder')

    def typing(self):
        return isinstance(self.focus_get(), (ttk.Entry, ttk.Combobox, ttk.Button, ttk.Checkbutton))

    def on_arrow(self, direction):
        if self.typing():
            return None
        self.step(direction)
        return 'break'

    def toggle_play(self, _event=None):
        if self.typing():
            return None
        self.preview()
        return 'break'

    def open_video(self):
        path = filedialog.askopenfilename(filetypes=[('Видео', '*.mp4 *.mov *.mkv *.avi *.ts *.m2ts *.mpg *.mpeg'), ('Все файлы', '*.*')])
        if not path:
            return
        probe = executable('ffprobe')
        if not probe:
            messagebox.showerror('FFmpeg', 'Не найден fmpeg/bin/ffprobe.exe')
            return
        self.stop_playback()
        self.status.set('Читаю видео…')
        self.update_idletasks()
        try:
            info = probe_video(path, probe)
        except RuntimeError as exc:
            messagebox.showerror('Видео', str(exc))
            self.status.set('Не удалось открыть видео')
            return
        self.source.set(path)
        self.duration = info['duration']
        self.video_width = info['width']
        self.video_height = info['height']
        self.fps = info['fps']
        self.crop_rect = None
        self.crop_mode = False
        self.crop_ready = False
        self.crop_origin = None
        self.crop_label.configure(text='Crop: весь кадр')
        size = f'{info["width"] or "?"}×{info["height"] or "?"}'
        self.info.set(f'{Path(path).name}    ·    {size}    ·    {stamp(self.duration)}')
        self.start.set('00:00:00')
        self.end.set(stamp(self.duration))
        self.slider.configure(to=max(self.duration, 1))
        self.total_label.configure(text=stamp(self.duration))
        self.position.set(0)
        self.thumb_cache.clear()
        self.filmstrip_view = None
        self.update_position_label()
        self.draw_timeline()
        self.draw_filmstrip()
        self.show_frame(0)
        self.status.set('Видео готово')

    def choose_model(self):
        selected = filedialog.askdirectory(title='Выберите папку с realesrgan-ncnn-vulkan.exe', initialdir=self.model_dir.get() or str(Path.home()))
        if not selected:
            return
        folder = Path(selected)
        if not (folder / 'realesrgan-ncnn-vulkan.exe').is_file() or not (folder / 'models').is_dir():
            messagebox.showerror('Модель', 'Нужна папка с realesrgan-ncnn-vulkan.exe и подпапкой models')
            return
        self.model_dir.set(str(folder))
        self.save_settings(silent=True)

    def choose_rtx(self):
        selected = filedialog.askopenfilename(title='Выберите sdr2hdr_cli.exe', filetypes=[('sdr2hdr_cli.exe', 'sdr2hdr_cli.exe'), ('EXE', '*.exe')])
        if selected:
            self.rtx_exe.set(selected)
            self.save_settings(silent=True)

    def save_settings(self, silent=False):
        data = {
            'model_dir': self.model_dir.get(),
            'preset': self.preset.get(),
            'deinterlace': self.deinterlace.get(),
            'field_order': self.field_order.get(),
            'ai_mode': self.ai_mode.get(),
            'rtx_exe': self.rtx_exe.get(),
            'sharpness': self.sharpness.get(),
            'contrast': self.contrast.get(),
            'saturation': self.saturation.get(),
            'nvidia': self.nvidia.get(),
            'zoom': self.zoom.get(),
        }
        try:
            user_settings.save(self.settings_file, data)
            if not silent:
                self.status.set('Настройки сохранены')
        except OSError as exc:
            messagebox.showerror('Настройки', str(exc))

    def close_app(self):
        self.stop_playback()
        if self.frame_process and self.frame_process.poll() is None:
            self.frame_process.terminate()
        if self.process and self.process.poll() is None:
            self.process.terminate()
        self.save_settings(silent=True)
        self.destroy()

    def seconds(self, value):
        return parse_time(value)


    def scrub(self, value):
        if self.playing:
            self.stop_playback()
        self.now_label.configure(text=stamp(float(value)))
        self.update_position_label()
        self.draw_timeline()
        self.preview_token += 1
        token = self.preview_token
        self.draw_filmstrip()
        self.after(80, lambda: self.show_frame(float(value)) if token == self.preview_token else None)

    def filter_changed(self, _value=None):
        self.update_filter_labels()
        if not self.source.get():
            return
        self.preview_token += 1
        token = self.preview_token
        self.after(120, lambda: self.show_frame(self.position.get()) if token == self.preview_token else None)

    def update_filter_labels(self):
        for key, (label, fmt) in self.filter_labels.items():
            label.configure(text=fmt.format(getattr(self, key).get()))

    def reset_filters(self):
        self.sharpness.set(0)
        self.contrast.set(1)
        self.saturation.set(1)
        self.filter_changed()

    def live_filters(self, crop=True):
        return build_filters(
            None,
            self.crop_rect if crop else None,
            self.deinterlace.get(),
            self.field_order.get(),
            self.sharpness.get(),
            self.contrast.get(),
            self.saturation.get(),
        )

    def show_frame(self, position):
        if not self.source.get() or not executable('ffmpeg'):
            return
        if self.frame_process and self.frame_process.poll() is None:
            self.frame_process.terminate()
        token = self.preview_token
        path = self.source.get()
        filters = self.live_filters(crop=not self.crop_mode)
        scale = 'scale=960:540:force_original_aspect_ratio=decrease,pad=ceil(iw/2)*2:ceil(ih/2)*2'
        preview_filters = f'{filters},{scale}' if filters else scale
        def load():
            cmd = [executable('ffmpeg'), '-v', 'error', '-ss', str(position), '-i', path, '-frames:v', '1', '-vf', preview_filters, '-f', 'image2pipe', '-vcodec', 'mjpeg', '-']
            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            self.frame_process = process
            data, _ = process.communicate()
            if process.returncode == 0 and data:
                try:
                    image = Image.open(io.BytesIO(data)).copy()
                    self.after(0, lambda: self.paint(image) if token == self.preview_token else None)
                except Exception:
                    pass
        threading.Thread(target=load, daemon=True).start()

    def wheel_seek(self, event):
        if self.duration:
            step = 1 / self.fps if event.state & 1 else 1
            value = max(0, min(self.duration, self.position.get() - event.delta / 120 * step))
            self.position.set(value)
            self.scrub(value)
        return 'break'

    def filmstrip_seek(self, event):
        if not self.duration:
            return
        left, span = self.visible_range()
        value = max(0, min(self.duration, left + event.x / max(self.filmstrip.winfo_width(), 1) * span))
        value = round(value * self.fps) / self.fps
        self.position.set(value)
        self.scrub(value)

    def draw_filmstrip(self):
        if not hasattr(self, 'filmstrip'):
            return
        c = self.filmstrip
        c.delete('all')
        self.thumb_images = []
        if not self.duration or not self.source.get():
            return
        width = max(c.winfo_width(), 1)
        left, span = self.visible_range()
        count = max(1, (width + 129) // 130)
        cell = width / count
        samples = [min(self.duration, left + (i + .5) * span / count) for i in range(count)]
        for i, t in enumerate(samples):
            x = i * cell
            key = (self.source.get(), round(t, 2))
            photo = self.thumb_cache.get(key)
            if photo:
                self.thumb_cache.move_to_end(key)
                self.thumb_images.append(photo)
                c.create_image(x + cell / 2, 37, image=photo)
            else:
                c.create_rectangle(x, 0, x + cell, 74, fill='#1d2938', outline='#354155')
            c.create_text(x + 4, 88, text=stamp(t), anchor='w', fill=MUTED, font=(FONT, 8))
        x = (self.position.get() - left) / max(span, .001) * width
        c.create_line(x, 0, x, 98, fill='#ffffff', width=2)
        view = (self.source.get(), round(left, 2), round(span, 2), width)
        if view == self.filmstrip_view:
            return
        self.filmstrip_view = view
        self.thumb_token += 1
        token = self.thumb_token
        def load_thumbs():
            for t in samples:
                if token != self.thumb_token:
                    return
                key = (view[0], round(t, 2))
                if key in self.thumb_cache:
                    self.thumb_cache.move_to_end(key)
                    continue
                cmd = [executable('ffmpeg'), '-v', 'error', '-ss', str(t), '-i', view[0], '-frames:v', '1', '-vf', 'scale=130:74:force_original_aspect_ratio=decrease,pad=130:74:(ow-iw)/2:(oh-ih)/2', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-']
                result = subprocess.run(cmd, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                if result.returncode or not result.stdout:
                    continue
                try:
                    frame = Image.open(io.BytesIO(result.stdout)).copy()
                    def accept(frame=frame, key=key):
                        if token == self.thumb_token:
                            self.thumb_cache[key] = ImageTk.PhotoImage(frame)
                            self.thumb_cache.move_to_end(key)
                            while len(self.thumb_cache) > THUMB_CACHE_LIMIT:
                                self.thumb_cache.popitem(last=False)
                            self.draw_filmstrip()
                    self.after(0, accept)
                except Exception:
                    pass
        threading.Thread(target=load_thumbs, daemon=True).start()

    def split_menu(self):
        if not self.duration:
            return
        cut = self.position.get()
        try:
            a, b = self.seconds(self.start.get()), self.seconds(self.end.get())
        except ValueError:
            return
        if not a < cut < b:
            self.status.set('Поставьте бегунок между A и B')
            return
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label='Оставить до разреза', command=lambda: self.set_cut(self.end, cut))
        menu.add_command(label='Оставить после разреза', command=lambda: self.set_cut(self.start, cut))
        menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def set_cut(self, marker, cut):
        marker.set(stamp(cut))
        self.draw_timeline()
        self.status.set('Граница фрагмента: ' + stamp(cut))

    def paint(self, image):
        self.canvas.delete('all')
        width, height = max(self.canvas.winfo_width(), 2), max(self.canvas.winfo_height(), 2)
        image.thumbnail((width, height))
        self.frame_image = ImageTk.PhotoImage(image)
        self.canvas.create_image(width//2, height//2, image=self.frame_image)
        self.preview_bounds = ((width-image.width)/2, (height-image.height)/2, image.width, image.height)
        if self.crop_mode:
            self.crop_ready = True

    def begin_crop(self):
        if not self.source.get() or not self.video_width or not self.video_height:
            return
        if self.playing:
            self.stop_playback()
        self.crop_mode = True
        self.crop_ready = False
        self.crop_origin = None
        self.crop_label.configure(text='Crop: выделите область на видео мышью')
        self.preview_token += 1
        self.show_frame(self.position.get())

    def reset_crop(self):
        self.crop_rect = None
        self.crop_mode = False
        self.crop_ready = False
        self.crop_origin = None
        self.crop_label.configure(text='Crop: весь кадр')
        self.preview_token += 1
        self.show_frame(self.position.get())

    def crop_point(self, event):
        if not self.preview_bounds:
            return None
        x, y, w, h = self.preview_bounds
        return max(x, min(x+w, event.x)), max(y, min(y+h, event.y))

    def crop_down(self, event):
        if not self.crop_mode or not self.crop_ready:
            return
        self.crop_origin = self.crop_point(event)
        self.canvas.delete('crop_selection')

    def crop_drag(self, event):
        if not self.crop_mode or not self.crop_origin:
            return
        x1, y1 = self.crop_origin
        x2, y2 = self.crop_point(event)
        self.canvas.delete('crop_selection')
        self.canvas.create_rectangle(x1, y1, x2, y2, outline=ACCENT, width=2, dash=(5, 3), tags='crop_selection')

    def crop_up(self, event):
        if not self.crop_mode or not self.crop_origin or not self.preview_bounds:
            return
        x1, y1 = self.crop_origin
        x2, y2 = self.crop_point(event)
        px, py, pw, ph = self.preview_bounds
        left, right = sorted((x1, x2))
        top, bottom = sorted((y1, y2))
        x = max(0, min(self.video_width-2, int((left-px)/pw*self.video_width)//2*2))
        y = max(0, min(self.video_height-2, int((top-py)/ph*self.video_height)//2*2))
        right_px = min(self.video_width//2*2, int((right-px)/pw*self.video_width)//2*2)
        bottom_px = min(self.video_height//2*2, int((bottom-py)/ph*self.video_height)//2*2)
        w, h = right_px-x, bottom_px-y
        self.crop_origin = None
        if w < 16 or h < 16:
            self.crop_label.configure(text='Crop: выделите область побольше')
            self.canvas.delete('crop_selection')
            return
        self.crop_rect = (x, y, w, h)
        self.crop_mode = False
        self.crop_ready = False
        self.crop_label.configure(text=f'Crop: {w}×{h}, x={x}, y={y}')
        self.preview_token += 1
        self.show_frame(self.position.get())

    def step(self, direction):
        self.position.set(max(0, min(self.duration, self.position.get() + direction/self.fps)))
        self.scrub(self.position.get())

    def mark(self, variable):
        variable.set(stamp(self.position.get()))
        self.draw_timeline()

    def copy_time(self, value):
        self.clipboard_clear()
        self.clipboard_append(stamp(value))
        self.update()
        self.status.set('Время скопировано: ' + stamp(value))

    def copy_playhead_time(self):
        self.copy_time(self.position.get())

    def update_position_label(self):
        if not hasattr(self, 'position_label') or not self.slider.winfo_exists():
            return
        self.position_label.configure(text=stamp(self.position.get()))
        width = self.slider.winfo_width()
        if width <= 1:
            return
        label_width = self.position_label.winfo_reqwidth()
        fraction = self.position.get() / max(self.duration, 1)
        x = int(12 + fraction * max(width - 24, 1) - label_width / 2)
        self.position_label.place(in_=self.slider, x=max(0, min(width - label_width, x)), y=-30)

    def goto_marker(self, variable):
        try:
            value = self.seconds(variable.get())
        except ValueError as exc:
            messagebox.showerror('Время', str(exc))
            return
        value = max(0.0, min(self.duration, value))
        self.position.set(value)
        self.scrub(value)

    def show_entry_menu(self, event, entry):
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label='Вырезать', command=lambda: entry.event_generate('<<Cut>>'))
        menu.add_command(label='Копировать', command=lambda: entry.event_generate('<<Copy>>'))
        menu.add_command(label='Вставить', command=lambda: entry.event_generate('<<Paste>>'))
        menu.add_separator()
        menu.add_command(label='Вставить время бегунка', command=lambda: (entry.delete(0, tk.END), entry.insert(0, stamp(self.position.get()))))
        menu.add_command(label='Выделить всё', command=lambda: entry.select_range(0, tk.END))
        menu.tk_popup(event.x_root, event.y_root)

    def show_slider_menu(self, event):
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label='Копировать время бегунка', command=self.copy_playhead_time)
        menu.add_command(label='Установить A по бегунку', command=lambda: self.mark(self.start))
        menu.add_command(label='Установить B по бегунку', command=lambda: self.mark(self.end))
        menu.tk_popup(event.x_root, event.y_root)

    def show_timeline_menu(self, event):
        if not self.duration:
            return
        left, span = self.visible_range()
        value = max(0, min(self.duration, left + (event.x-12) / max(self.timeline.winfo_width()-24, 1) * span))
        value = round(value * self.fps) / self.fps
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label='Скопировать время ' + stamp(value), command=lambda: self.copy_time(value))
        menu.add_command(label='Перейти сюда', command=lambda: (self.position.set(value), self.scrub(value)))
        menu.add_command(label='Установить A здесь', command=lambda: (self.start.set(stamp(value)), self.draw_timeline()))
        menu.add_command(label='Установить B здесь', command=lambda: (self.end.set(stamp(value)), self.draw_timeline()))
        menu.tk_popup(event.x_root, event.y_root)

    def marker_x(self, seconds):
        left, span = self.visible_range()
        return 12 + (self.timeline.winfo_width()-24) * (seconds-left) / max(span, 0.001)

    def visible_range(self):
        span = max(self.duration / self.zoom.get(), 1 / self.fps)
        left = max(0, min(int(self.position.get() / span) * span, self.duration-span))
        return left, span

    def marker_seconds(self, variable):
        try:
            return self.seconds(variable.get())
        except ValueError:
            return None

    def draw_timeline(self):
        if not hasattr(self, 'timeline'):
            return
        c = self.timeline
        c.delete('all')
        width = c.winfo_width()
        c.create_line(12, 16, width-12, 16, fill='#354155', width=8)
        if not self.duration:
            return
        left, span = self.visible_range()
        c.create_text(12, 36, text=stamp(left), fill=MUTED, anchor='sw', font=(FONT, 8))
        c.create_text(width-12, 36, text=stamp(left+span), fill=MUTED, anchor='se', font=(FONT, 8))
        a, b = self.marker_seconds(self.start), self.marker_seconds(self.end)
        if a is not None and b is not None:
            x1, x2 = self.marker_x(a), self.marker_x(b)
            c.create_line(x1, 16, x2, 16, fill=ACCENT, width=8)
            for x, color, label in [(x1, '#5de0a6', 'A'), (x2, '#ffb86b', 'B')]:
                if 0 <= x <= width:
                    c.create_polygon(x-8, 2, x+8, 2, x+8, 29, x-8, 29, fill=color)
                    c.create_text(x, 15, text=label, fill='#10151d', font=(FONT + ' Semibold', 10))
        playhead = 12 + max(width - 24, 1) * (self.position.get() - left) / max(span, .001)
        c.create_line(playhead, 7, playhead, 25, fill=INK, width=2)
        c.create_polygon(playhead-5, 27, playhead+5, 27, playhead, 33, fill=INK, outline='')

    def timeline_down(self, event):
        if not self.duration:
            return
        a, b = self.marker_seconds(self.start), self.marker_seconds(self.end)
        if a is None or b is None:
            self.drag_marker = 'seek'
            self.timeline_drag(event)
            return
        ax, bx = self.marker_x(a), self.marker_x(b)
        nearest = 'start' if abs(event.x-ax) <= abs(event.x-bx) else 'end'
        self.drag_marker = nearest if min(abs(event.x-ax), abs(event.x-bx)) < 22 else 'seek'
        self.timeline_drag(event)

    def timeline_drag(self, event):
        if not self.duration or not self.drag_marker:
            return
        left, span = self.visible_range()
        value = max(0, min(self.duration, left + (event.x-12) / max(self.timeline.winfo_width()-24, 1) * span))
        value = round(value * self.fps) / self.fps
        a, b = self.marker_seconds(self.start), self.marker_seconds(self.end)
        if self.drag_marker == 'seek':
            self.position.set(value)
            self.scrub(value)
        elif self.drag_marker == 'start' and b is not None:
            self.start.set(stamp(min(value, b - 1/self.fps)))
        elif b is not None and a is not None:
            self.end.set(stamp(max(value, a + 1/self.fps)))
        self.draw_timeline()

    def filters(self):
        return build_filters(
            self.preset.get(),
            self.crop_rect,
            self.deinterlace.get(),
            self.field_order.get(),
            self.sharpness.get(),
            self.contrast.get(),
            self.saturation.get(),
        )

    def interval(self):
        start, end = self.seconds(self.start.get()), self.seconds(self.end.get())
        if end <= start or end > self.duration + 1:
            raise ValueError('Проверьте начало и конец фрагмента')
        return start, end

    def command(self, output, interval=None):
        if not self.source.get() or not executable('ffmpeg'):
            raise ValueError('Откройте видео и проверьте FFmpeg')
        start, end = interval or self.interval()
        if end <= start or end > self.duration + 1:
            raise ValueError('Проверьте начало и конец фрагмента')
        picture = picture_filters(self.sharpness.get(), self.contrast.get(), self.saturation.get())
        cuda_path = self.nvidia.get() and PRESETS[self.preset.get()] is None and not self.deinterlace.get() and not self.crop_rect and not picture
        cmd = [executable('ffmpeg'), '-hide_banner', '-y', '-ss', str(start)]
        if cuda_path:
            cmd += ['-hwaccel', 'cuda', '-hwaccel_output_format', 'cuda']
        cmd += ['-i', self.source.get(), '-t', str(end-start)]
        video_filter = self.filters() if not cuda_path else ''
        if video_filter:
            cmd += ['-vf', video_filter]
        codec = ['-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', '18', '-b:v', '0'] if self.nvidia.get() else ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18']
        pixel_format = [] if cuda_path else ['-pix_fmt', 'yuv420p']
        return cmd + codec + pixel_format + ['-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', output]

    def preview(self):
        try:
            self.interval()
        except ValueError as exc:
            messagebox.showerror('Предпросмотр', str(exc))
            return
        if self.playing:
            self.stop_playback()
            return
        self.playing = True
        self.play_button.configure(text='■  Остановить')
        threading.Thread(target=self.play_stream, daemon=True).start()

    def stop_playback(self):
        self.playing = False
        if hasattr(self, 'play_button'):
            self.play_button.configure(text='▶  Воспроизвести')
        for process in (self.play_process, self.audio_process):
            if process and process.poll() is None:
                process.terminate()

    def play_stream(self):
        try:
            start = max(self.position.get(), self.seconds(self.start.get()))
            end = self.seconds(self.end.get())
        except ValueError:
            self.after(0, self.stop_playback)
            return
        filters = self.live_filters()
        motion = 'fps=15,scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2'
        preview_filters = f'{filters},{motion}' if filters else motion
        cmd = [executable('ffmpeg'), '-v', 'error', '-ss', str(start), '-i', self.source.get(), '-t', str(end-start), '-vf', preview_filters, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
        self.play_process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        player = executable('ffplay')
        if player:
            audio_cmd = [player, '-nodisp', '-autoexit', '-loglevel', 'quiet', '-ss', str(start), '-t', str(end-start), '-vn', self.source.get()]
            self.audio_process = subprocess.Popen(audio_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        frame_size = 640*360*3
        index = 0
        began = time.monotonic()
        try:
            while self.playing and self.play_process.stdout:
                data = self.play_process.stdout.read(frame_size)
                if len(data) != frame_size:
                    break
                target = began + index/15
                if target > time.monotonic():
                    time.sleep(target-time.monotonic())
                image = Image.frombytes('RGB', (640, 360), data)
                position = start + index/15
                self.after(0, lambda frame=image, pos=position: self.play_frame(frame, pos))
                index += 1
        finally:
            self.after(0, self.stop_playback)


    def play_frame(self, image, position):
        if self.playing:
            self.paint(image)
            self.position.set(position)
            self.now_label.configure(text=stamp(position))
            self.update_position_label()
            self.draw_timeline()

    def export(self):
        if self.busy:
            return
        if not self.source.get():
            messagebox.showinfo('Видео', 'Сначала откройте видео')
            return
        try:
            interval = self.interval()
        except ValueError as exc:
            messagebox.showerror('Экспорт', str(exc))
            return
        output = filedialog.asksaveasfilename(defaultextension='.mp4', filetypes=[('MP4', '*.mp4')])
        if not output:
            return
        try:
            self.command(output, interval)
        except ValueError as exc:
            messagebox.showerror('Экспорт', str(exc))
            return
        self.cancelled = False
        self.set_busy(True)
        self.status.set('Экспорт выполняется…')
        self.progress['value'] = 0
        def run():
            try:
                from export_jobs import export_segments
                base = app_dir()
                bundled = bundled_dir() / 'realesrgan'
                custom = Path(self.model_dir.get()) if self.model_dir.get() else None
                model_dir = custom if custom and (custom / 'realesrgan-ncnn-vulkan.exe').is_file() else bundled if (bundled / 'realesrgan-ncnn-vulkan.exe').is_file() else base / 'realesrgan'
                if self.ai_mode.get() == 'NVIDIA RTX VSR 2×':
                    from rtx_export import export_rtx
                    export_rtx(self.source.get(), output, interval, self.filters(), executable('ffmpeg'), self.rtx_exe.get(), lambda process: setattr(self, 'process', process), self.report_progress)
                else:
                    export_segments([interval], output, lambda path, interval: self.command(path, interval), self.ai_mode.get() == 'SRVGGNetCompact 2×', self.source.get(), self.filters(), executable('ffmpeg'), executable('ffprobe'), model_dir, self.nvidia.get(), lambda process: setattr(self, 'process', process), self.report_progress)
                self.report_progress(100, 'Готово: ' + output)
            except Exception as exc:
                if self.cancelled:
                    self.report_progress(0, 'Экспорт отменён')
                else:
                    error = str(exc)
                    self.after(0, lambda: messagebox.showerror('Экспорт', error))
                    self.report_progress(0, 'Экспорт завершился с ошибкой')
            finally:
                self.after(0, lambda: self.set_busy(False))
        threading.Thread(target=run, daemon=True).start()

    def set_busy(self, busy):
        self.busy = busy
        state = 'disabled' if busy else 'normal'
        for button in (self.export_button, self.open_button, self.split_button):
            button.configure(state=state)
        if busy:
            self.stop_playback()
        self.play_button.configure(state=state)
        self.cancel_button.configure(state='normal' if busy else 'disabled')

    def report_progress(self, percent, label):
        def apply():
            if not self.winfo_exists():
                return
            try:
                self.progress.configure(value=percent)
                self.status.set(label)
            except tk.TclError:
                pass
        try:
            self.after(0, apply)
        except tk.TclError:
            pass

    def cancel(self):
        if not self.busy:
            return
        self.cancelled = True
        self.status.set('Отмена экспорта…')
        if self.process and self.process.poll() is None:
            self.process.terminate()


if __name__ == '__main__':
    App().mainloop()
