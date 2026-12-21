"""The pictures the plugin shows, in white only, like Stream Dock's own knobs (Mic, Brightness).

- knob: one segment of the N4 Pro control bar, 176 x 112
- key: a key face, 144 x 144

Both show a label (the mouse model or "Mouse"), the battery (gauge and percent, a bolt while charging),
the value the action controls in large type (the DPI, "1000" Hz, "0.7" mm, "ON"...) with its unit and,
for everything but the DPI, a caption naming the setting ("POLLING"), and one dot per choice with the
current one filled. Drawn at 4x and scaled down for smooth edges. Text uses Pillow's built-in font, so no
system font is needed.

The input is a plain view model (`Picture`): strings and numbers, no domain objects.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

S = 4  # supersampling
WHITE = (255, 255, 255, 255)
DIM = (255, 255, 255, 70)
KNOB_SIZE = (176, 112)
KEY_SIZE = (144, 144)
KEY_BACKGROUND = (0, 0, 0, 255)


@dataclass(frozen=True)
class Picture:
    """What one knob segment or key face shows."""

    label: str  # top left: the mouse model or "Mouse"
    value: str | None  # in large type; None = nothing read yet ("----")
    unit: str = ""  # beside (knob) or under (key) the value: "DPI", "Hz", "mm"
    active: int | None = None  # the filled dot (1-based)
    count: int = 0  # how many dots (0 or more than MAX_DOTS: none)
    percent: int | None = None  # battery; None = not known ("--")
    charging: bool = False  # a bolt before the battery
    caption: str = ""  # names the setting ("POLLING"); empty for the DPI


def _font(size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size * S)


class _Canvas:
    def __init__(self, size: tuple[int, int], background=(0, 0, 0, 0)):
        self.size = size
        self.img = Image.new("RGBA", (size[0] * S, size[1] * S), background)
        self.d = ImageDraw.Draw(self.img)

    def width_of(self, text: str, size: float) -> float:
        return self.d.textlength(text, font=_font(size)) / S

    def text(self, x: float, y: float, text: str, size: float, fill=WHITE) -> None:
        self.d.text((x * S, y * S), text, font=_font(size), fill=fill)

    def fitted_text(self, x: float, y: float, text: str, size: float, max_width: float) -> None:
        """Text shrunk (down to 60 %) until it fits `max_width`, then cut with an ellipsis."""
        s = size
        while s > size * 0.6 and self.width_of(text, s) > max_width:
            s -= 0.5
        while len(text) > 1 and self.width_of(text, s) > max_width:
            text = text[:-2] + "…"
        self.text(x, y + (size - s) * 0.6, text, s)

    def battery(self, right: float, top: float, percent: int | None, charging: bool, size: float = 15) -> float:
        """ "[gauge] 64%" ending at `right`; returns where it starts (x)."""
        text = "--" if percent is None else f"{percent}%"
        tw = self.width_of(text, size)
        self.text(right - tw, top, text, size)
        gx1 = right - tw - 6
        gx0 = gx1 - 24
        gy0, gy1 = top + 3, top + 14
        d = self.d
        d.rounded_rectangle([gx0 * S, gy0 * S, gx1 * S, gy1 * S], radius=2.5 * S, outline=WHITE, width=round(1.8 * S))
        d.rectangle([(gx1 + 1) * S, (gy0 + 3.5) * S, (gx1 + 3) * S, (gy1 - 3.5) * S], fill=WHITE)  # terminal
        inner = (gx0 + 2.5, gy0 + 2.5, gx1 - 2.5, gy1 - 2.5)
        if percent is None:
            d.rectangle([v * S for v in inner], fill=DIM)
        elif percent > 0:
            span = (inner[2] - inner[0]) * max(0.08, min(percent, 100) / 100)  # a sliver stays visible at 1 %
            d.rectangle([inner[0] * S, inner[1] * S, (inner[0] + span) * S, inner[3] * S], fill=WHITE)
        start = gx0
        if charging and percent is not None:
            bx = gx0 - 11
            bolt = [
                (bx + 6, top + 1),
                (bx + 1, top + 9.5),
                (bx + 5, top + 9.5),
                (bx + 3, top + 17),
                (bx + 9, top + 7.5),
                (bx + 5, top + 7.5),
                (bx + 7, top + 1),
            ]
            d.polygon([v * S for pt in bolt for v in pt], fill=WHITE)
            start = bx
        return start

    def dots(self, x0: float, y: float, active: int | None, count: int, gap: float = 15, r: float = 4) -> None:
        for i in range(count):
            cx = x0 + i * gap
            box = [(cx - r) * S, (y - r) * S, (cx + r) * S, (y + r) * S]
            if active == i + 1:
                self.d.ellipse(box, fill=WHITE)
            else:
                self.d.ellipse(box, outline=DIM, width=round(1.6 * S))

    def centered_text(self, y: float, text: str, size: float) -> None:
        self.text((self.size[0] - self.width_of(text, size)) / 2, y, text, size)

    def done(self) -> Image.Image:
        return self.img.resize(self.size, Image.LANCZOS)


MAX_DOTS = 12  # more choices than this get no dots


def _dot_spacing(count: int, span: float) -> tuple[float, float]:
    """(gap, radius) of `count` dots in `span` pixels: 15 / 4 while they fit, tighter beyond."""
    if count <= 1:
        return 15, 4
    gap = min(15.0, span / (count - 1))
    return gap, min(4.0, gap * 0.34)


def draw_knob(p: Picture) -> Image.Image:
    """A control bar segment: label and battery on top, the value large with its unit (and caption) beside it."""
    label, value, unit, active, count, caption = p.label, p.value, p.unit, p.active, p.count, p.caption
    c = _Canvas(KNOB_SIZE)
    battery_start = c.battery(158, 22, p.percent, p.charging)
    c.fitted_text(18, 22, label, 15, max_width=battery_start - 18 - 8)
    number = "----" if value is None else value
    side = max(c.width_of(caption, 12), c.width_of(unit, 13))
    size = 30.0
    while size > 20 and 17 + c.width_of(number, size) + 6 + side > KNOB_SIZE[0] - 6:
        size -= 1
    c.text(17, 44 + (30 - size) * 0.6, number, size)
    x = 17 + c.width_of(number, size) + 6
    if caption:
        c.text(x, 46, caption, 12)
        if unit:
            c.text(x, 60, unit, 13)
    elif unit:
        c.text(x, 58, unit, 13)
    if 0 < count <= MAX_DOTS:
        gap, r = _dot_spacing(count, KNOB_SIZE[0] - 44)
        c.dots(22, 93, active, count, gap=gap, r=r)
    return c.done()


def draw_key(p: Picture) -> Image.Image:
    """A key face: label and battery on top, the value large in the middle, the unit and caption under it."""
    label, value, unit, active, count, caption = p.label, p.value, p.unit, p.active, p.count, p.caption
    c = _Canvas(KEY_SIZE, KEY_BACKGROUND)
    battery_start = c.battery(134, 12, p.percent, p.charging, size=14)
    c.fitted_text(12, 12, label, 14, max_width=battery_start - 12 - 6)
    number = "----" if value is None else value
    size = 40
    while size > 24 and c.width_of(number, size) > 124:
        size -= 1
    two_lines = bool(caption and unit)
    top = 37 if two_lines else 42  # two lines under the value: lift it a little
    c.text((144 - c.width_of(number, size)) / 2, top + (40 - size) * 0.5, number, size)
    if two_lines:
        c.centered_text(82, unit, 13)
        c.centered_text(98, caption, 12)
    elif caption or unit:
        c.centered_text(92, unit or caption, 13)
    if 0 < count <= MAX_DOTS:
        gap, r = _dot_spacing(count, 120)
        c.dots((144 - (count - 1) * gap) / 2, 124, active, count, gap=gap, r=r)
    return c.done()


def data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
