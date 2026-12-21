"""How values are encoded in the registers: lift-off, polling codes, the DPI table. Pure functions."""

from __future__ import annotations

from .errors import BadReply
from .models import ALL_POLLING_RATES, DPI_MIN, MAX_STEPS, LiftOffKind


def clamp_dpi(raw: int, dpi_max: int, step: int) -> int:
    """A DPI value in DPI_MIN..dpi_max, rounded to the nearest multiple of `step` (half up)."""
    c = min(max(raw, DPI_MIN), dpi_max)
    return min((c + step // 2) // step * step, dpi_max)


def polling_hz(code: int) -> int | None:
    """The rate of a polling register code, or None for a code the protocol does not define."""
    return next((hz for hz, c in ALL_POLLING_RATES if c == code), None)


def encode_lift_off(tenths: int, kind: LiftOffKind) -> tuple[int, int] | None:
    """The two payload bytes of a 07/02 write for `tenths`, or None when the kind cannot take it."""
    if kind is LiftOffKind.TENTHS:
        return (0x02, tenths) if tenths in (7, 10, 20) else None
    return {10: (0x01, 0x00), 20: (0x01, 0x01)}.get(tenths)


def decode_lift_off(mode: int, value: int, kind: LiftOffKind) -> int | None:
    """Tenths of a millimetre from a 07/82 answer (mode at [7], value at [8]); None = a layout not known.

    A tenths mouse answers mode 2 and the value; any other mode is not a value this protocol writes and is
    never taken for 1 mm. A millimetre mouse answers mode 0 for 1 mm and 1 for 2 mm.
    """
    if kind is LiftOffKind.TENTHS:
        return value if mode == 2 else None
    return {0: 10, 1: 20}.get(mode)


def lift_off_verified(raw: tuple[int, int], tenths: int, kind: LiftOffKind) -> bool:
    """Whether a 07/82 answer (bytes [7], [8]) says `tenths` was taken.

    On a tenths mouse the answer must be the very bytes written; on a millimetre mouse it must decode to it.
    """
    encoded = encode_lift_off(tenths, kind)
    if encoded is None:
        return False
    if kind is LiftOffKind.TENTHS:
        return tuple(raw) == encoded
    return decode_lift_off(raw[0], raw[1], kind) == tenths


def parse_dpi_table(data: list[int]) -> tuple[int, list[int], list[int], bool]:
    """(active step, X DPI per step, Y DPI per step, active was out of range) from bytes [7..38] of a 05/84 answer.

    The active step can be outside 1..count after an interrupted table write: it is clamped, and flagged.
    """
    active, count = data[0], data[1]
    if not 1 <= count <= MAX_STEPS:
        raise BadReply(f"bad DPI step count {count}")
    xs = [data[2 + i * 5 + 1] | data[2 + i * 5 + 2] << 8 for i in range(count)]
    ys = [data[2 + i * 5 + 3] | data[2 + i * 5 + 4] << 8 for i in range(count)]
    clamped = min(max(active, 1), count)
    return clamped, xs, ys, clamped != active


def build_dpi_table(active: int, xs: list[int], ys: list[int]) -> list[int]:
    """The payload of a 05/04 table write: [active, count, (index, x lo, x hi, y lo, y hi) per step]."""
    table = [active, len(xs)]
    for i, (x, y) in enumerate(zip(xs, ys, strict=True)):
        table += [i + 1, x & 0xFF, x >> 8, y & 0xFF, y >> 8]
    return table
