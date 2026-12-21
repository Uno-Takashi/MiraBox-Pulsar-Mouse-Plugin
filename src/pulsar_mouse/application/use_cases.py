"""The use cases: discover devices, read one, change a setting. They work only through the ports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..domain.devices import DeviceInfo, numbered_names, resolve
from ..domain.errors import (
    DeviceNotFound,
    InvalidValue,
    MouseAsleep,
    MouseChanged,
    NoAnswer,
    NoDongle,
    NotSupported,
    VerifyFailed,
)
from ..domain.models import MAX_PROFILES
from ..domain.settings import Battery, Settings
from ..domain.writes import check_color, check_int, check_static, led_color_write, plan
from .ports import MouseGateway, MouseSession

BUSY_RETRIES = 8  # reads again after a "no radio link" answer right after a write


@dataclass(frozen=True)
class DeviceSummary:
    """A device as a menu or a list shows it."""

    id: str
    name: str  # numbered when two devices have the same name
    aliases: tuple[str, ...] = ()
    connection: str = ""  # "cable", "1K dongle", "8K dongle"
    link_pid: int = 0
    mouse_pid: int = 0


@dataclass(frozen=True)
class Reading:
    device: DeviceInfo
    settings: Settings


def list_devices(gateway: MouseGateway) -> list[DeviceSummary]:
    """The connected devices for a menu; identical names get a number."""
    devices = gateway.discover()
    return [
        DeviceSummary(d.id, name, d.aliases, d.link.connection, d.link.link_pid, d.link.mouse_pid)
        for d, name in zip(devices, numbered_names(devices), strict=True)
    ]


def find_device(gateway: MouseGateway, device_id: str = "") -> DeviceInfo:
    """The device a setting refers to ("" = the first one). Raises NoDongle or DeviceNotFound."""
    devices = gateway.discover()
    if not devices:
        raise NoDongle("no Pulsar dongle (3710:5402, 5403, 5404) or cabled Pulsar mouse found")
    device = resolve(devices, device_id)
    if device is None:
        raise DeviceNotFound(f"device {device_id} is not connected")
    return device


def read_settings(gateway: MouseGateway, device: DeviceInfo, profile: int | None = None) -> Settings:
    """Everything: battery, the global registers, and `profile` (default: the active one)."""
    if profile is not None:
        check_int("profile", profile, 1, MAX_PROFILES)
    with gateway.session(device) as session:
        return session.read_settings(profile)


def read_battery(gateway: MouseGateway, device: DeviceInfo) -> Battery:
    with gateway.session(device) as session:
        return session.read_battery()


def read_firmware(gateway: MouseGateway, device: DeviceInfo) -> bytes:
    with gateway.session(device) as session:
        return session.read_firmware()


def read_device(gateway: MouseGateway, device_id: str = "") -> Reading:
    """Find a device by its setting and read it."""
    device = find_device(gateway, device_id)
    return Reading(device, read_settings(gateway, device))


def change_device(gateway: MouseGateway, device_id: str, setting: str, value: Any) -> Reading:
    """Find a device by its setting and change one setting on it."""
    device = find_device(gateway, device_id)
    return Reading(device, change_setting(gateway, device, setting, value))


def change_setting(
    gateway: MouseGateway,
    device: DeviceInfo,
    setting: str,
    value: Any,
    profile: int | None = None,
    step: int | None = None,
    active: int | None = None,
    speed: int | None = None,
) -> Settings:
    """Change one setting: check, read, plan, write, read back, verify. Returns the settings read back.

    Raises InvalidValue (a value this mouse does not take), NotSupported (a mouse not in the model table, a
    setting this mouse or connection does not have), MouseChanged (another mouse answers than the one found),
    VerifyFailed (the value did not stick), MouseAsleep or NoDongle. Nothing is written when the mouse
    already has the value.
    """
    check_static(setting, value, profile=profile, speed=speed)
    with gateway.session(device) as session:
        link = session.link
        if link.mouse_pid != device.link.mouse_pid:
            raise MouseChanged(f"mouse 0x{link.mouse_pid:04x} answers, not 0x{device.link.mouse_pid:04x}")
        if not link.can_write:
            raise NotSupported(f"unknown mouse 0x{link.mouse_pid:04x}: not writing")
        before = session.read_settings(profile)
        if profile is not None and profile > before.profile_count:
            raise InvalidValue(f"profile {profile} out of 1..{before.profile_count}")
        if setting == "led_color":
            return _paint(session, before, check_color(value), profile)
        p = plan(setting, link, before, value, step=step, active=active, speed=speed)
        if p is None:
            return before
        for w in p.writes:
            session.write(w)
        after = _read_back(session, profile)
        if not p.verify(after):
            raise VerifyFailed(f"the mouse did not take {p.what}")
        return after


def _read_back(session: MouseSession, profile: int | None) -> Settings:
    # Right after some writes (a new step count) the mouse answers "no radio link" for a moment: ask again.
    for attempt in range(BUSY_RETRIES + 1):
        try:
            return session.read_settings(profile)
        except MouseAsleep as e:
            if isinstance(e, NoAnswer) or attempt == BUSY_RETRIES:
                raise
            session.wait_busy()
    raise AssertionError("unreachable")  # pragma: no cover


def _paint(session: MouseSession, s: Settings, rgb: tuple[int, int, int], profile: int | None) -> Settings:
    """Paint every DPI stage (the LED shows the active stage's colour); repaint the stages that did not take once."""
    stages = range(1, len(s.steps) + 1)
    todo = [n for n in stages if session.read_led_color(s.profile, n) != rgb]
    if not todo:
        return s
    for _ in range(2):
        for n in todo:
            session.write(led_color_write(s, n, rgb))
        todo = [n for n in stages if session.read_led_color(s.profile, n) != rgb]
        if not todo:
            after = _read_back(session, profile)
            if after.led_color != rgb:
                raise VerifyFailed(f"the mouse did not take the LED colour {rgb}")
            return after
    raise VerifyFailed(f"the mouse did not take the LED colour for DPI steps {todo}")
