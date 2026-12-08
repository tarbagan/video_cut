# Dub Cut

## Готовая Windows-сборка

Запустите `dist/DubCut.exe`. Папка `dist/fmpeg/bin` должна находиться рядом с EXE. Для самостоятельной пересборки: `py -3.12 -m pip install pillow pyinstaller`, затем `py -3.12 -m PyInstaller --onefile --windowed --name DubCut app.py` и скопируйте `fmpeg` в `dist`.

Модель Real-ESRGAN встроена в готовый EXE. Для самостоятельной сборки скачайте [официальный пакет Real-ESRGAN для Windows](https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-windows.zip), распакуйте в `realesrgan` и добавьте к команде PyInstaller: `--add-data "realesrgan\models;realesrgan\models" --add-binary "realesrgan\realesrgan-ncnn-vulkan.exe;realesrgan" --add-binary "realesrgan\vcomp140.dll;realesrgan"`. Просмотр со звуком использует `ffplay -nodisp` без отдельного окна.

Кнопка «Папка модели…» выбирает внешнюю установку Real-ESRGAN. Нужно указать папку, где лежат `realesrgan-ncnn-vulkan.exe` и `models`; выбор сохраняется в настройках пользователя.

Простое Windows GUI для точной нарезки видео с FFmpeg, деинтерлейсом BWDIF и шаблонами кадрирования.

## Запуск

Установите Python 3.10+ и запустите `py -3.12 app.py`. Программа автоматически использует `fmpeg/bin/ffmpeg.exe`, `ffplay.exe` и `ffprobe.exe`; если их там нет, ищет в PATH.

Выберите видео, задайте начало и конец, формат кадра и сохраните MP4. Предпросмотр показывает первые 10 секунд выбранного фрагмента с фильтрами.

Режим ИИ использует Real-ESRGAN `realesr-animevideov3` и Vulkan GPU. Экспорт требует временного места для PNG кадров и может занимать много времени на длинных видео.

На NVIDIA по умолчанию используется NVENC. При исходном формате без кадрирования декодирование и деинтерлейс также выполняются CUDA. Кадрирование использует обычные фильтры FFmpeg перед NVENC. ИИ модель работает через Vulkan, поскольку Real-ESRGAN NCNN использует этот интерфейс GPU.
