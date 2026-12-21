"""The pictures (adapters/render/pictures.py), drawn from plain `Picture` view models."""

import base64
import io

import pytest
from PIL import Image

from pulsar_mouse.adapters import render
from pulsar_mouse.adapters.render import Picture, pictures

DPI = Picture("X2H V3", "800", "DPI", 2, 4, 64, False)


def white_only(img):
    raw = img.tobytes()
    px = (raw[i : i + 4] for i in range(0, len(raw), 4))
    colors = {(r, g, b) for r, g, b, a in px if a > 200}
    return colors and all(r == g == b for r, g, b in colors)


def test_sizes():
    assert render.draw_knob(DPI).size == render.KNOB_SIZE == (176, 112)
    assert render.draw_key(DPI).size == render.KEY_SIZE == (144, 144)


def test_knob_is_transparent_and_white_only():
    img = render.draw_knob(Picture("X2H V3", "800", "DPI", 2, 4, 64, True))
    assert img.getpixel((0, 0))[3] == 0  # the control bar shows through
    assert white_only(img)
    assert white_only(render.draw_knob(Picture("X2H V3", "1000", "Hz", 4, 4, 64, False, "POLLING")))


def test_key_has_a_black_face():
    assert render.draw_key(DPI).getpixel((0, 0)) == (0, 0, 0, 255)
    assert white_only(render.draw_key(Picture("X2H V3", "ON", "", None, 0, 64, False, "MOTION SYNC")))


@pytest.mark.parametrize("draw", [render.draw_knob, render.draw_key])
def test_every_state_draws(draw):
    pictures_ = {
        draw(DPI).tobytes(),
        draw(Picture("X2H V3", "1600", "DPI", 3, 4, 64, False)).tobytes(),  # another step
        draw(Picture("X2H V3", "800", "DPI", 2, 4, 64, True)).tobytes(),  # charging
        draw(Picture("X2H V3", "800", "DPI", 2, 4, 9, False)).tobytes(),  # low battery
        draw(Picture("X2H V3", "800", "DPI", 2, 4, 0, False)).tobytes(),  # empty battery
        draw(Picture("Mouse", "800", "DPI", 2, 4, 64, False)).tobytes(),  # other label
        draw(Picture("Mouse", None, "DPI")).tobytes(),  # nothing read yet
    }
    assert len(pictures_) == 7


@pytest.mark.parametrize("draw", [render.draw_knob, render.draw_key])
def test_every_control_draws(draw):
    pictures_ = {
        draw(Picture("X2H V3", "1000", "Hz", 4, 4, 64, False, "POLLING")).tobytes(),
        draw(Picture("X2H V3", "500", "Hz", 3, 4, 64, False, "POLLING")).tobytes(),
        draw(Picture("X2H V3", "0.7", "mm", 1, 3, 64, False, "LIFT-OFF")).tobytes(),
        draw(Picture("X2H V3", "2", "of 6", 2, 6, 64, False, "PROFILE")).tobytes(),
        draw(Picture("X2H V3", "3", "ms", 4, 12, 64, False, "DEBOUNCE")).tobytes(),  # twelve dots, packed closer
        draw(Picture("X2H V3", "5", "min", 5, 7, 64, False, "SLEEP")).tobytes(),
        draw(Picture("X2H V3", "10", "%", 2, 6, 64, False, "LOW POWER")).tobytes(),
        draw(Picture("X2H V3", "ON", "", None, 0, 64, False, "RIPPLE")).tobytes(),
        draw(Picture("X2H V3", "OFF", "", None, 0, 64, False, "RIPPLE")).tobytes(),
        draw(Picture("X2H V3", "N/A", "", None, 0, None, False, "SLEEP")).tobytes(),
        draw(Picture("X2H V3", "7", "", 1, 1, 64, False)).tobytes(),  # one dot, no unit
    }
    assert len(pictures_) == 11


@pytest.mark.parametrize("draw", [render.draw_knob, render.draw_key])
def test_the_caption_changes_the_picture(draw):
    plain = Picture("X2H V3", "4", "ms", 1, 4, 64, False)
    captioned = Picture("X2H V3", "4", "ms", 1, 4, 64, False, "DEBOUNCE")
    assert draw(plain).tobytes() != draw(captioned).tobytes()


@pytest.mark.parametrize("draw", [render.draw_knob, render.draw_key])
def test_long_values_still_draw(draw):
    draw(Picture("Feinmann F01 with a very long name", "26000", "DPI", 6, 6, 100, True))
    draw(Picture("X2H V3", "8000", "Hz", 7, 7, 100, True, "A VERY LONG CAPTION"))
    draw(Picture("X2H V3", "123456789", "DPI", 1, 40, 100, True))  # too many choices for dots: none drawn


def test_dot_spacing():
    assert pictures._dot_spacing(1, 132) == (15, 4)
    assert pictures._dot_spacing(4, 132) == (15, 4)
    gap, r = pictures._dot_spacing(12, 120)
    assert gap < 15 and r < 4 and 11 * gap <= 120


def test_data_url_is_png():
    url = render.data_url(render.draw_key(DPI))
    assert url.startswith("data:image/png;base64,")
    assert Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).format == "PNG"
