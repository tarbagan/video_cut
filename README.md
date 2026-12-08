# Dub Cut

## Готовая Windows-сборка

Запустите `dist/DubCut.exe`. Папка `dist/fmpeg/bin` должна находиться рядом с EXE. Для самостоятельной пересборки: `py -3.12 -m pip install pillow pyinstaller`, затем `py -3.12 -m PyInstaller --onefile --windowed --name DubCut app.py` и скопируйте `fmpeg` в `dist`.

Для ИИ увеличения 2× положите официальный пакет Real-ESRGAN NCNN Vulkan в `dist/realesrgan` (EXE и папка `models`). В готовой локальной сборке он уже скопирован. Просмотр со звуком использует `ffplay -nodisp` без отдельного окна.

Простое Windows GUI для точной нарезки видео с FFmpeg, деинтерлейсом BWDIF и шаблонами кадрирования.

## Запуск

Установите Python 3.10+ и запустите `py -3.12 app.py`. Программа автоматически использует `fmpeg/bin/ffmpeg.exe`, `ffplay.exe` и `ffprobe.exe`; если их там нет, ищет в PATH.

Выберите видео, задайте начало и конец, формат кадра и сохраните MP4. Предпросмотр показывает первые 10 секунд выбранного фрагмента с фильтрами.

Режим ИИ использует Real-ESRGAN `realesr-animevideov3` и Vulkan GPU. Экспорт требует временного места для PNG кадров и может занимать много времени на длинных видео.
