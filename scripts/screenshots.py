"""Render the documentation images into docs/images from the plugin's own drawing code.

    uv run python scripts/screenshots.py

- knob-states.png  control bar segments (2x): the DPI in several states, then the other knob controls
- key-states.png   key faces (2x): the DPI in several states, then the other key presses
- icons.png        the plugin, category and action icons
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pulsar_mouse.adapters import render  # noqa: E402

OUT = ROOT / "docs" / "images"
STEPS = 4
# label, value, unit, active dot, dot count, percent, charging, caption-on-the-picture, caption under it
DPI_STATES = [
    ("X2H V3", "800", "DPI", 2, STEPS, 64, False, "", "Reading"),
    ("X2H V3", "1600", "DPI", 3, STEPS, 64, False, "", "Turned right"),
    ("X2H V3", "400", "DPI", 1, STEPS, 9, False, "", "Low battery"),
    ("X2H V3", "3200", "DPI", 4, STEPS, 72, True, "", "Charging"),
    ("Mouse", "800", "DPI", 2, STEPS, 64, False, "", 'Label "Mouse"'),
    ("Mouse", None, "DPI", None, 0, None, False, "", "No reading yet"),
]
KNOB_CONTROLS = [
    ("X2H V3", "1000", "Hz", 4, 4, 64, False, "POLLING", "Polling rate"),
    ("Xlite v4", "8000", "Hz", 7, 7, 90, False, "POLLING", "Polling, 8K dongle"),
    ("X2H V3", "0.7", "mm", 1, 3, 64, False, "LIFT-OFF", "Lift-off distance"),
    ("X2H V3", "2", "of 6", 2, 6, 64, False, "PROFILE", "Profile"),
    ("X2H V3", "3", "ms", 4, 11, 64, False, "DEBOUNCE", "Debounce"),
    ("X2H V3", "5", "min", 5, 7, 64, False, "SLEEP", "Sleep timer"),
]
KEY_CONTROLS = [
    ("X2H V3", "1000", "Hz", 4, 4, 64, False, "POLLING", "Polling rate"),
    ("X2H V3", "1.0", "mm", 2, 3, 64, False, "LIFT-OFF", "Lift-off distance"),
    ("X2H V3", "2", "of 6", 2, 6, 64, False, "PROFILE", "Next profile"),
    ("X2H V3", "ON", "", None, 0, 64, False, "MOTION SYNC", "Motion sync"),
    ("X2H V3", "OFF", "", None, 0, 64, False, "ANGLE SNAP", "Angle snapping"),
    ("X2H V3", "ON", "", None, 0, 64, False, "RIPPLE", "Ripple control"),
]
SCALE = 2
GAP = 24
CAPTION = 28
BACKGROUND = (24, 24, 28, 255)


def caption(d: ImageDraw.ImageDraw, x: float, y: float, width: float, text: str) -> None:
    font = ImageFont.load_default(size=13 * SCALE)
    tw = d.textlength(text, font=font)
    d.text((x + (width - tw) / 2, y), text, font=font, fill=(200, 200, 205, 255))


def sheet(draw, size: tuple[int, int], rows: list[list[tuple]], name: str) -> None:
    w, h = size[0] * SCALE, size[1] * SCALE
    columns = max(len(r) for r in rows)
    row_height = h + CAPTION * SCALE
    img = Image.new("RGBA", (GAP + columns * (w + GAP), GAP + len(rows) * (row_height + GAP // 2)), BACKGROUND)
    d = ImageDraw.Draw(img)
    for j, row in enumerate(rows):
        y = GAP + j * (row_height + GAP // 2)
        for i, (label, value, unit, active, count, percent, charging, inner, text) in enumerate(row):
            picture = render.Picture(label, value, unit, active, count, percent, charging, inner)
            tile = draw(picture).resize((w, h), Image.LANCZOS)
            face = Image.new("RGBA", (w, h), (0, 0, 0, 255))  # the device's black screen
            face.alpha_composite(tile)
            x = GAP + i * (w + GAP)
            img.alpha_composite(face, (x, y))
            caption(d, x, y + h + 8, w, text)
    img.save(OUT / name, optimize=True)


def icons() -> None:
    folder = ROOT / "com.unotakashi.pulsarmouse.sdPlugin" / "static" / "img"
    names = ["plugin.png", "category.png", "icon-knob.png", "icon-key.png"]
    tiles = [Image.open(folder / n).convert("RGBA") for n in names]
    img = Image.new("RGBA", (GAP + sum(t.width + GAP for t in tiles), GAP * 2 + 144), BACKGROUND)
    x = GAP
    for t in tiles:
        img.alpha_composite(t, (x, GAP + (144 - t.height) // 2))
        x += t.width + GAP
    img.save(OUT / "icons.png", optimize=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    sheet(render.draw_knob, render.KNOB_SIZE, [DPI_STATES, KNOB_CONTROLS], "knob-states.png")
    sheet(render.draw_key, render.KEY_SIZE, [DPI_STATES, KEY_CONTROLS], "key-states.png")
    icons()
    print(f"wrote docs images to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
