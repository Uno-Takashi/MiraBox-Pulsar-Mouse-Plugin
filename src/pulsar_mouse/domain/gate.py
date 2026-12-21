"""The write rules: which register may be written, with which value, over which connection.

Every frame an adapter sends passes `write_verdict` first. Reads (register bit 7 set) always pass. A write
passes only if its register is in `ALLOWED_WRITES`, the mouse is in the model table, and the value is one
this mouse and connection can take. The rules follow XliteMouseControl's trust gate
(Sources/TrustGate.swift, `writeVerdict`), narrowed by this project's policy.
"""

from __future__ import annotations

from collections.abc import Sequence

from .codecs import encode_lift_off
from .link import Link

# Pulsar Fusion 1.0.5.4's write registers (category << 8 | register) minus the factory reset (01/0C), the
# profile reset (02/05) and the unused 05/02, as XliteMouseControl lists them (`confirmedWrites`).
CONFIRMED_WRITES: frozenset[int] = frozenset(
    {
        0x0109,  # polling rate
        0x0206,  # active profile
        0x0303,  # LED brightness
        0x0304,  # LED effect and breathing speed
        0x0401,  # button binding
        0x0403,  # debounce
        0x0501,  # active DPI step
        0x0504,  # DPI table
        0x0505,  # DPI stage colour
        0x0603,  # macro registers
        0x0604,
        0x0605,
        0x0606,
        0x0702,  # lift-off distance
        0x0703,  # ripple control
        0x0704,  # angle snapping
        0x0705,  # motion sync
        0x0805,  # sleep timer
        0x0808,  # low-power threshold
        0x0809,  # 8K dongle status LED
    }
)
# Not written by this project (yet): button remapping and macros. Resets are not in the list at all.
EXCLUDED_WRITES: frozenset[int] = frozenset({0x0401, 0x0603, 0x0604, 0x0605, 0x0606})
ALLOWED_WRITES: frozenset[int] = CONFIRMED_WRITES - EXCLUDED_WRITES
NEVER_WRITTEN: frozenset[int] = frozenset({0x010C, 0x0205})  # factory reset, profile reset


def write_verdict(category: int, register: int, payload: Sequence[int], link: Link) -> str | None:
    """None if this request may be sent over `link`, else why not. `payload` starts at frame byte 7."""
    if register & 0x80:
        return None  # reads always pass
    reg = category << 8 | register
    if reg not in ALLOWED_WRITES:
        return f"register {category:02x}/{register:02x} is never written"
    model = link.model
    if model is None:
        return f"unknown mouse 0x{link.mouse_pid:04x}: not writing"
    first = payload[0] if len(payload) > 0 else 0
    second = payload[1] if len(payload) > 1 else 0
    if reg in (0x0805, 0x0808) and not model.has_battery:
        return f"{model.short_name} has no battery: no sleep or low-power setting"
    if reg == 0x0809 and not link.has_status_led:
        return "only the 8K dongle 3710:5403 has the status LED"
    if reg == 0x0109 and first not in {code for _, code in link.polling_rates}:
        return f"polling code 0x{first:02x} is not offered on the {link.connection}"
    if reg == 0x0702 and not any(encode_lift_off(t, model.lift_off) == (first, second) for t in model.lift_off_choices):
        return f"lift-off bytes {first:02x} {second:02x} are not an encoding {model.short_name} takes"
    if reg == 0x0403 and first > model.debounce_max:
        return f"debounce {first} ms is over {model.debounce_max} ms"
    return None
