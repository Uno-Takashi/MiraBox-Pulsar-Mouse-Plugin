"""Draw the plugin's static images into com.unotakashi.pulsarmouse.sdPlugin/static/img.

    uv run python scripts/make_images.py

- plugin.png      144 x 144  plugin icon: a mouse painted with a cyan -> violet -> pink gradient
- category.png     56 x 56   category icon in the action list (white line)
- icon-knob.png    72 x 72   action icons in the action list (white line)
- icon-key.png     72 x 72
- knob.png        176 x 112  what a knob shows before the first reading (adapters/render)
- key.png         144 x 144  what a key shows before the first reading
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pulsar_mouse.adapters import render  # noqa: E402

OUT = ROOT / "com.unotakashi.pulsarmouse.sdPlugin" / "static" / "img"
S = 4
WHITE = (255, 255, 255, 255)


def mouse_outline(size: int, box: tuple[float, float, float, float], width: float, color=WHITE) -> Image.Image:
    """A mouse (body, button split, wheel) in `box` of a size x size picture, on transparent."""
    img = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    w = round(width * S)
    d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=(x1 - x0) / 2 * S, outline=color, width=w)
    cx = (x0 + x1) / 2
    d.line([cx * S, (y0 + 1) * S, cx * S, (y0 + (y1 - y0) * 0.38) * S], fill=color, width=round(width * 0.85 * S))
    ww, wh = (x1 - x0) * 0.2, (y1 - y0) * 0.19
    wy = y0 + (y1 - y0) * 0.14
    d.rounded_rectangle([(cx - ww / 2) * S, wy * S, (cx + ww / 2) * S, (wy + wh) * S], radius=ww / 2 * S, fill=color)
    return img


def gradient(size: int, stops) -> Image.Image:
    """A diagonal gradient through `stops`, top-left to bottom-right."""
    ramp = Image.linear_gradient("L").rotate(45, resample=Image.BICUBIC, expand=True)
    k = ramp.width
    ramp = ramp.crop((k // 4, k // 4, k - k // 4, k - k // 4)).resize((size, size), Image.BICUBIC)
    n = len(stops) - 1

    def color(v: int):
        t = v / 255 * n
        i = min(int(t), n - 1)
        f = t - i
        return tuple(round(a + (b - a) * f) for a, b in zip(stops[i], stops[i + 1], strict=True))

    table = [color(v) for v in range(256)]
    bands = [ramp.point([c[i] for c in table]) for i in range(3)]
    return Image.merge("RGB", bands).convert("RGBA")


def plugin_icon() -> Image.Image:
    size = 144
    bg = Image.new("RGBA", (size * S, size * S), (12, 10, 26, 255))
    glow = Image.new("L", bg.size, 0)
    ImageDraw.Draw(glow).ellipse([22 * S, 18 * S, 122 * S, 118 * S], fill=90)
    violet = Image.new("RGBA", bg.size, (150, 90, 255, 0))
    violet.putalpha(glow.filter(ImageFilter.GaussianBlur(30 * S)))
    bg.alpha_composite(violet)
    art = mouse_outline(size, (48, 20, 96, 112), 7)
    paint = gradient(size * S, [(0, 234, 255), (150, 90, 255), (255, 46, 196)])
    paint.putalpha(art.getchannel("A"))
    halo = paint.convert("RGBa").filter(ImageFilter.GaussianBlur(6 * S)).convert("RGBA")
    bg.alpha_composite(halo)
    bg.alpha_composite(paint)
    return bg.resize((size, size), Image.LANCZOS)


def white_icon(size: int, key_frame: bool) -> Image.Image:
    if key_frame:  # a key: the mouse inside a rounded square
        img = mouse_outline(size, (size * 0.36, size * 0.24, size * 0.64, size * 0.76), size / 18)
        d = ImageDraw.Draw(img)
        m = size * 0.1
        d.rounded_rectangle(
            [m * S, m * S, (size - m) * S, (size - m) * S],
            radius=size * 0.18 * S,
            outline=WHITE,
            width=round(size / 22 * S),
        )
    else:  # a knob: the mouse with a dial arc beside it
        img = mouse_outline(size, (size * 0.18, size * 0.2, size * 0.5, size * 0.8), size / 18)
        d = ImageDraw.Draw(img)
        c, r = size * 0.72, size * 0.17
        d.arc(
            [(c - r) * S, (size / 2 - r) * S, (c + r) * S, (size / 2 + r) * S],
            140,
            400,
            fill=WHITE,
            width=round(size / 20 * S),
        )
        d.line([c * S, (size / 2) * S, c * S, (size / 2 - r) * S], fill=WHITE, width=round(size / 20 * S))
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    images = {
        "plugin.png": plugin_icon(),
        "category.png": mouse_outline(56, (18, 6, 38, 50), 3.6).resize((56, 56), Image.LANCZOS),
        "icon-knob.png": white_icon(72, key_frame=False),
        "icon-key.png": white_icon(72, key_frame=True),
        "knob.png": render.draw_knob(render.Picture("Mouse", None, "DPI")),
        "key.png": render.draw_key(render.Picture("Mouse", None, "DPI")),
    }
    for name, img in images.items():
        img.save(OUT / name, optimize=True)
    print(f"wrote {len(images)} images to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
