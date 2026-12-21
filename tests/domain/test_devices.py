"""Devices, ids, resolving a saved id, and the cable / dongle merge (domain/devices.py). Pure: no adapters."""

import pytest

from pulsar_mouse.domain import devices
from pulsar_mouse.domain.devices import DeviceInfo, FoundDevice, build_devices, make_device_id, parse_device_id
from pulsar_mouse.domain.link import Link

X2H = Link(0x5402, 0x3403)
XLITE_8K = Link(0x5403, 0x3401)
X2_8K = Link(0x5404, 0x3402)
X2_CABLE = Link(0x3402, 0x3402)
WIRED = Link(0x1401, 0x1401)


def found(link, address, serial="", product=""):
    return FoundDevice(address, link, serial, product)


def test_names():
    assert build_devices([found(X2H, b"a")])[0].name == "X2H V3 (1K dongle)"
    assert build_devices([found(Link(0x5404, 0), b"a")])[0].name == "no mouse paired (8K dongle)"
    assert build_devices([found(Link(0x5402, 0x3414), b"a")])[0].name == "unknown mouse 0x3414 (1K dongle)"
    assert build_devices([found(WIRED, b"a")])[0].name == "Xlite V3 Wired (cable)"


def test_device_properties():
    [d] = build_devices([found(X2H, b"a", "", "1K Dongle")])
    assert d.model.short_name == "X2H V3" and not d.wired and d.product == "1K Dongle" and d.address == b"a"
    assert d.matches(d.id) and not d.matches("other")


def test_ids_from_the_path_are_stable_and_distinct():
    a = make_device_id(0x5402, 0x3403, b"path-a")
    assert a == make_device_id(0x5402, 0x3403, b"path-a") and a.startswith("5402-3403-p") and len(a) == 21
    assert a != make_device_id(0x5402, 0x3403, b"path-b")


def test_serial_ids():
    [d] = build_devices([found(X2H, b"a", serial="AB12-34")])
    assert d.id == "5402-3403-sAB1234"


@pytest.mark.parametrize("serial", ["", "000000", "FFFF", "--", None])
def test_placeholder_serials_are_not_trusted(serial):
    assert devices.usable_serial(serial) == ""


def test_a_shared_serial_is_not_trusted():
    a, b = build_devices([found(X2H, b"a", "X1"), found(X2H, b"b", "X1")])
    assert "-p" in a.id and "-p" in b.id and a.id != b.id


def test_the_same_serial_on_two_kinds_of_link_is_trusted():
    a, b = build_devices([found(X2H, b"a", "X1"), found(XLITE_8K, b"b", "X1")])
    assert a.id.endswith("sX1") and b.id.endswith("sX1")


def test_parse_device_id():
    assert parse_device_id("5402-3403-p0123456789") == (0x5402, 0x3403, "p0123456789")
    assert parse_device_id("bad") is None and parse_device_id("") is None and parse_device_id(None) is None


def test_order_dongles_first_then_cables():
    out = build_devices([found(WIRED, b"w"), found(XLITE_8K, b"x"), found(X2H, b"h")])
    assert [d.link.link_pid for d in out] == [0x5402, 0x5403, 0x1401]


def test_a_cabled_mouse_merges_with_its_dongle():
    [dongle] = build_devices([found(X2_8K, b"dongle")])
    [cable] = build_devices([found(X2_CABLE, b"cable")])
    [merged] = build_devices([found(X2_8K, b"dongle"), found(X2_CABLE, b"cable")])
    assert merged.id == dongle.id and merged.aliases == (cable.id,) and merged.address == b"cable" and merged.wired
    assert merged.name == "X2 V3 (cable)"


def test_ambiguous_merges_are_not_made():
    out = build_devices([found(X2_8K, b"d1"), found(Link(0x5402, 0x3402), b"d2"), found(X2_CABLE, b"c")])
    assert len(out) == 3
    out = build_devices([found(X2_8K, b"d"), found(X2_CABLE, b"c1"), found(X2_CABLE, b"c2")])
    assert len(out) == 3


def test_a_merged_device_keeps_its_dongle_position():
    out = build_devices([found(X2_CABLE, b"c"), found(X2_8K, b"d"), found(X2H, b"h"), found(WIRED, b"w")])
    assert [d.name for d in out] == ["X2H V3 (1K dongle)", "X2 V3 (cable)", "Xlite V3 Wired (cable)"]


def test_an_id_not_made_here_still_sorts():
    odd = DeviceInfo("custom", b"x", WIRED)
    assert build_devices([]) == [] and devices._order(odd)[0] == 1


# --- resolve ---


@pytest.fixture
def desk():
    return build_devices(
        [found(X2H, b"h"), found(XLITE_8K, b"x"), found(X2_8K, b"d"), found(X2_CABLE, b"c"), found(WIRED, b"w")]
    )


def test_resolve_empty_is_the_first_device(desk):
    assert devices.resolve(desk, "") is desk[0]
    assert devices.resolve([], "") is None


def test_resolve_by_id_and_by_alias(desk):
    assert devices.resolve(desk, desk[2].id) is desk[2]
    assert devices.resolve(desk, desk[2].aliases[0]) is desk[2]


def test_resolve_unknown_ids(desk):
    assert devices.resolve(desk, "nonsense") is None
    assert devices.resolve(desk, "5402-9999-pdeadbeef00") is None


def test_resolve_the_same_dongle_with_another_mouse():
    old = make_device_id(0x5402, 0x3403, b"h")
    [now] = build_devices([found(Link(0x5402, 0x3401), b"h")])
    assert now.id != old and devices.resolve([now], old) is now


def test_resolve_the_mouse_on_another_port_only_when_unique():
    old = make_device_id(0x5402, 0x3403, b"old-port")
    one = build_devices([found(X2H, b"new-port")])
    assert devices.resolve(one, old) is one[0]
    two = build_devices([found(X2H, b"p1"), found(X2H, b"p2")])
    assert devices.resolve(two, old) is None


def test_resolve_an_unpaired_dongle_id_finds_nothing_by_mouse():
    assert devices.resolve(build_devices([found(X2H, b"h")]), make_device_id(0x5404, 0, b"zzz")) is None


def test_resolve_the_cable_id_after_the_cable_is_unplugged():
    [cable] = build_devices([found(X2_CABLE, b"c")])
    dongle_only = build_devices([found(X2_8K, b"d")])
    assert devices.resolve(dongle_only, cable.id) is dongle_only[0]


def test_numbered_names():
    two = build_devices([found(X2H, b"p1"), found(X2H, b"p2"), found(WIRED, b"w")])
    assert devices.numbered_names(two) == ["X2H V3 (1K dongle) #1", "X2H V3 (1K dongle) #2", "Xlite V3 Wired (cable)"]
