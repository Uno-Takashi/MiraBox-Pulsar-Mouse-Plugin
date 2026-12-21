"""Small builders for domain objects, shared by the tests of every layer."""

from __future__ import annotations

from dataclasses import replace

from pulsar_mouse.domain.devices import DeviceInfo, make_device_id
from pulsar_mouse.domain.link import Link
from pulsar_mouse.domain.settings import Settings

X2H_1K = Link(0x5402, 0x3403)


def make_settings(link: Link = X2H_1K, **changes) -> Settings:
    """An X2H V3 behind a 1K dongle as the simulator starts it, with `changes` applied."""
    base = Settings(
        link=link,
        profile=1,
        active_profile=1,
        profile_count=6,
        active_step=2,
        steps=(400, 800, 1600, 3200),
        steps_y=(400, 800, 1600, 3200),
        lift_off_tenths=10,
        lift_off_raw=(2, 10),
        polling_code=0x08,
        angle_snap=False,
        ripple=False,
        motion_sync=False,
        debounce_ms=3,
        led_effect=1,
        led_brightness=128,
        led_speed=0,
        led_color=(255, 255, 255),
        battery=64,
        charging=False,
        sleep_seconds=60,
        low_power=10,
    )
    if not link.has_battery:
        base = replace(base, battery=None, sleep_seconds=None, low_power=None)
    return replace(base, **changes)


def make_device(link: Link = X2H_1K, address: bytes = b"path-1", **changes) -> DeviceInfo:
    return DeviceInfo(id=make_device_id(link.link_pid, link.mouse_pid, address), address=address, link=link, **changes)
