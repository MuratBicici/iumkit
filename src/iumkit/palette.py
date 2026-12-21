"""Samples a dark, readable theme from a picture."""

import math

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QImageReader

KEYS = ("base", "surface", "hover", "border", "text", "muted", "accent", "accent2")
DEFAULT = {"base": "#131520", "surface": "#212436", "hover": "#30354f", "border": "#363b59",
           "text": "#e4e6f1", "muted": "#b0b4ca", "accent": "#949edb", "accent2": "#ba94db"}
GRID = QSize(64, 36)
BINS = 36


def _hsl(r: int, g: int, b: int) -> tuple[float, float, float]:
    r, g, b = r / 255, g / 255, b / 255
    high, low = max(r, g, b), min(r, g, b)
    light, spread = (high + low) / 2, high - low
    if not spread:
        return 0.0, 0.0, light
    saturation = min(1.0, spread / (1 - abs(2 * light - 1)))
    if high == r:
        hue = (g - b) / spread % 6
    elif high == g:
        hue = (b - r) / spread + 2
    else:
        hue = (r - g) / spread + 4
    return hue * 60, saturation, light


def _rgb(hue: float, saturation: float, light: float) -> tuple[int, int, int]:
    hue %= 360
    c = (1 - abs(2 * light - 1)) * saturation
    x, m = c * (1 - abs(hue / 60 % 2 - 1)), light - c / 2
    part = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(hue // 60) % 6]
    return tuple(int((v + m) * 255 + 0.5) for v in part)


def luminance(color: tuple[int, int, int]) -> float:
    parts = [v / 255 / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in color]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _accent(hue: float, saturation: float, base: tuple[int, int, int]) -> tuple[int, int, int]:
    """Lighter and lighter until it reads well (7:1) on the dark base."""
    for step in range(14):
        color = _rgb(hue, saturation, 0.62 + step * 0.02)
        if contrast(color, base) >= 7:
            return color
    return _rgb(hue, saturation, 0.90)


def from_pixels(pixels: list[tuple[int, int, int]]) -> dict[str, str]:
    weight, cos, sin, vivid = ([0.0] * BINS for _ in range(4))
    for r, g, b in pixels:
        hue, saturation, light = _hsl(r, g, b)
        chroma = saturation * (1 - abs(2 * light - 1))
        if chroma < 0.10 or not 0.12 <= light <= 0.94:
            continue
        i, w, angle = int(hue // 10) % BINS, chroma * chroma, math.radians(hue)
        weight[i] += w
        cos[i] += w * math.cos(angle)
        sin[i] += w * math.sin(angle)
        vivid[i] += w * saturation

    if not pixels or sum(weight) / len(pixels) < 0.0002:  # a grey picture gets a neutral theme
        hue1 = hue2 = 230.0
        sat1 = sat2 = 0.10
        tint = 0.06
    else:
        smooth = [weight[i] + 0.5 * (weight[i - 1] + weight[(i + 1) % BINS]) for i in range(BINS)]

        def around(i: int) -> tuple[float, float]:
            near = (i - 1, i, (i + 1) % BINS)
            return math.degrees(math.atan2(sum(sin[j] for j in near), sum(cos[j] for j in near))) % 360, sum(vivid[j] for j in near) / sum(weight[j] for j in near)

        main = max(range(BINS), key=lambda i: smooth[i])
        far = [i for i in range(BINS) if min(abs(i - main), BINS - abs(i - main)) >= 5 and weight[i] > 0]
        hue1, raw1 = around(main)
        second = max(far, key=lambda i: smooth[i], default=None)
        if second is not None and smooth[second] >= 0.12 * smooth[main]:
            hue2, raw2 = around(second)
        else:
            hue2, raw2 = (hue1 + 40) % 360, raw1
        sat1, sat2 = (max(0.50, min(0.85, raw)) for raw in (raw1, raw2))
        tint = 0.24
    return _dark(hue1, sat1, hue2, sat2, tint)


def _dark(hue1: float, sat1: float, hue2: float, sat2: float, tint: float) -> dict[str, str]:
    base = _rgb(hue1, tint, 0.10)
    return _named({"base": base, "surface": _rgb(hue1, tint, 0.17), "hover": _rgb(hue1, tint, 0.25), "border": _rgb(hue1, tint, 0.28),
              "text": _rgb(hue1, tint + 0.06, 0.92), "muted": _rgb(hue1, tint * 0.8, 0.74),
              "accent": _accent(hue1, sat1, base), "accent2": _accent(hue2, sat2, base)})


def _named(colors: dict[str, tuple[int, int, int]]) -> dict[str, str]:
    return {key: "#{:02x}{:02x}{:02x}".format(*colors[key]) for key in KEYS}


def from_hue(hue: int) -> dict[str, str]:
    """A dark theme around one colour; -1 is grey."""
    return _dark(230, 0.10, 230, 0.10, 0.06) if hue < 0 else _dark(hue, 0.62, (hue + 40) % 360, 0.62, 0.24)


def light(colors: dict[str, str]) -> dict[str, str]:
    """The light version of a dark theme: the same hues, the lightness turned round."""
    def parts(key: str) -> tuple[float, float, float]:
        return _hsl(*(int(colors[key][i:i + 2], 16) for i in (1, 3, 5)))

    hue, saturation, _ = parts("accent")
    hue2, saturation2, _ = parts("accent2")
    tint = min(0.45, saturation * 0.55)
    base = _rgb(hue, tint, 0.965)

    def ink(hue: float, saturation: float) -> tuple[int, int, int]:
        for step in range(24):  # darker and darker until it reads well on the light base, also as a button under base-coloured text
            color = _rgb(hue, min(0.75, saturation), 0.50 - step * 0.015)
            if contrast(color, base) >= 5:
                return color
        return _rgb(hue, saturation, 0.15)

    return _named({"base": base, "surface": _rgb(hue, tint, 0.915), "hover": _rgb(hue, tint, 0.86), "border": _rgb(hue, tint * 0.8, 0.80),
                   "text": _rgb(hue, tint * 0.7, 0.12), "muted": _rgb(hue, tint * 0.4, 0.36), "accent": ink(hue, saturation), "accent2": ink(hue2, saturation2)})


def from_image(image: QImage) -> dict[str, str] | None:
    if image.isNull():
        return None
    small = image.scaled(GRID, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB888)
    data, stride = bytes(small.constBits()), small.bytesPerLine()
    return from_pixels([tuple(data[y * stride + x * 3:y * stride + x * 3 + 3]) for y in range(small.height()) for x in range(small.width())])


def from_file(path: str) -> dict[str, str] | None:
    reader = QImageReader(path)
    reader.setAllocationLimit(1024)
    size = reader.size()
    if size.isValid() and size.width() > 640:  # no need to decode a 4K picture in full
        reader.setScaledSize(size.scaled(640, 640, Qt.AspectRatioMode.KeepAspectRatio))
    return from_image(reader.read())
