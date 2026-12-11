"""Пресеты кадра и сборка цепочек FFmpeg-фильтров."""

PRESETS = {
    'Оригинал': None,
    'Вертикальное 9:16 · 1080×1920': (1080, 1920),
    'Пост 4:5 · 1080×1350': (1080, 1350),
    'Квадрат 1:1 · 1080×1080': (1080, 1080),
    'Широкое 16:9 · 1920×1080': (1920, 1080),
}

PARITY_OPTIONS = ['Авто', 'Верхнее первое (TFF)', 'Нижнее первое (BFF)']
_PARITY = {
    'Авто': 'auto',
    'Верхнее первое (TFF)': 'tff',
    'Нижнее первое (BFF)': 'bff',
}


def crop_filter(rect):
    x, y, w, h = rect
    return f'crop={w}:{h}:{x}:{y}'


def deinterlace_filter(field_order='Авто'):
    parity = _PARITY.get(field_order, 'auto')
    return f'bwdif=mode=send_field:parity={parity}:deint=all'


def picture_filters(sharpness=0.0, contrast=1.0, saturation=1.0):
    chain = []
    if abs(contrast - 1) > .01 or abs(saturation - 1) > .01:
        chain.append(f'eq=contrast={contrast:.3f}:saturation={saturation:.3f}')
    if sharpness > .01:
        chain.append(f'unsharp=5:5:{sharpness:.3f}:5:5:0')
    return chain


def build_filters(preset=None, crop=None, deinterlace=False, field_order='Авто',
                  sharpness=0.0, contrast=1.0, saturation=1.0):
    """Crop -> деинтерлейс -> цвет/резкость -> приведение к формату кадра."""
    chain = []
    if crop:
        chain.append(crop_filter(crop))
    if deinterlace:
        chain.append(deinterlace_filter(field_order))
    chain.extend(picture_filters(sharpness, contrast, saturation))
    size = PRESETS.get(preset)
    if size:
        w, h = size
        chain += [
            f'scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos',
            f'crop={w}:{h}',
        ]
    return ','.join(chain)
