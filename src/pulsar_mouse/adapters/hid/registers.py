"""The register reads: which request answers what, at which byte (docs/protocol.md, "Registers read")."""

from __future__ import annotations

from ...domain.codecs import decode_lift_off, parse_dpi_table
from ...domain.errors import BadReply, MouseAsleep
from ...domain.link import Link, identify
from ...domain.models import MAX_PROFILES, dongle_kind
from ...domain.settings import Battery, Settings
from .transport import Transport


def read_mouse_pid(t: Transport) -> int:
    """01/84: the paired mouse's PID, answered by the dongle itself (no radio round trip)."""
    r = t.read(0x01, 0x04, 0x04, timeout=0.5)
    return r[8] | r[9] << 8


def read_identity(t: Transport, link_pid: int) -> Link:
    """Who is behind this handle. A cable is its own mouse; a dongle answering 0 is asked twice more (as Fusion)."""
    if dongle_kind(link_pid) is None:
        return identify(link_pid, link_pid)
    pid = read_mouse_pid(t)
    for _ in range(2):
        if pid:
            break
        try:
            pid = read_mouse_pid(t)
        except MouseAsleep:
            pass
    return identify(link_pid, pid)


def read_battery(t: Transport) -> Battery:
    """08/81 percent at [6], 08/83 charging at [6]. A wired-only model has no battery (nothing is read)."""
    if not t.link.has_battery:
        return Battery(None, False)
    percent = min(t.read(0x08, 0x01, 0x01)[6], 100)
    try:
        charging = t.read(0x08, 0x03, 0x01)[6] != 0
    except MouseAsleep:
        charging = False  # a missed charging answer is not worth failing the reading for
    return Battery(percent, charging)


def read_active_profile(t: Transport) -> int:
    """02/86: the active profile at [7], or at [6] when [7] is 0 (the X2H V3 answers at [6])."""
    p = t.read(0x02, 0x06, 0x01)
    n = p[7] or p[6]
    if not 1 <= n <= MAX_PROFILES:
        raise BadReply(f"bad active profile {n}")
    return n


def read_profile_count(t: Transport) -> int:
    """02/82/10: the profile count at [6], then the profile ids 1..n. Another shape counts as 5 profiles."""
    p = t.read(0x02, 0x02, 0x10)
    n = p[6]
    if 1 <= n <= MAX_PROFILES and all(p[6 + i] == i for i in range(1, n + 1)):
        return n
    return 5


def read_firmware(t: Transport) -> bytes:
    """01/87: four bytes at [6..9] that XliteMouseControl reports as the firmware (meaning not decoded)."""
    return bytes(t.read(0x01, 0x07, 0x04)[6:10])


def read_led_color(t: Transport, profile: int, stage: int) -> tuple[int, int, int]:
    """05/85/05 [stage]: the LED colour of one DPI stage, RGB at [8..10] (the stage is echoed at [7])."""
    r = t.read(0x05, 0x05, 0x05, profile, [stage], accept=lambda reply: reply[7] == stage)
    return r[8], r[9], r[10]


def read_settings(t: Transport, profile: int | None = None) -> Settings:
    """Every register read: the global ones and one profile (default: the active one)."""
    link = t.link
    battery = read_battery(t)
    active_profile = read_active_profile(t)
    p = profile or active_profile
    profile_count = read_profile_count(t)
    active, xs, ys, out_of_range = parse_dpi_table(t.read(0x05, 0x04, 0x15, p)[7:39])
    lod = t.read(0x07, 0x02, 0x03, p)
    polling = t.read(0x01, 0x09, 0x02)[7]
    angle_snap = t.read(0x07, 0x04, 0x02)[7] != 0
    ripple = t.read(0x07, 0x03, 0x02)[7] != 0
    motion_sync = t.read(0x07, 0x05, 0x02)[7] != 0
    debounce = t.read(0x04, 0x03, 0x03)[7]
    sleep_seconds = low_power = None
    if link.has_battery:
        sl = t.read(0x08, 0x05, 0x03)
        sleep_seconds = sl[7] | sl[8] << 8
        low_power = t.read(0x08, 0x08, 0x02)[7]
    dongle_led = None
    if link.has_status_led:
        # The dongle LED belongs to the mouse's active profile; a missed answer is a gap, never an error.
        try:
            dongle_led = t.read(0x08, 0x09, 0x02, active_profile, timeout=1.0)[7]
        except MouseAsleep:
            dongle_led = None
    brightness = t.read(0x03, 0x03, 0x03, p, [0x01])[8]
    fx = t.read(0x03, 0x04, 0x0F, p, [0x01])
    color = read_led_color(t, p, 1)
    return Settings(
        link=link,
        profile=p,
        active_profile=active_profile,
        profile_count=profile_count,
        active_step=active,
        steps=tuple(xs),
        steps_y=tuple(ys),
        active_out_of_range=out_of_range,
        lift_off_tenths=decode_lift_off(lod[7], lod[8], link.lift_off_kind),
        lift_off_raw=(lod[7], lod[8]),
        polling_code=polling,
        angle_snap=angle_snap,
        ripple=ripple,
        motion_sync=motion_sync,
        debounce_ms=debounce,
        led_effect=fx[8],
        led_brightness=brightness,
        led_speed=fx[11],
        led_color=color,
        battery=battery.percent,
        charging=battery.charging,
        sleep_seconds=sleep_seconds,
        low_power=low_power,
        dongle_led=dongle_led,
    )
