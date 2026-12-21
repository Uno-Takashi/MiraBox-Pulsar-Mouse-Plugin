"""The wire: 64-byte frames, and one request at a time over an open HID handle.

Pulsar Fusion 1.0.5.4's protocol as documented by AnyByte/XliteMouseControl (MIT; Sources/Dongle.swift).

Frame:   [0] 0 on requests, [1] category, [2] register (| 0x80 = read), [3] sub/length,
         [6] profile (0 = global), [7...] payload, [62..63] u16le sum of bytes 0..61.
Reply:   [0] status (0x01 answer, 0x02 waiting for the mouse, 0x05 no radio link), [1..2] echo,
         [6] value or profile echo, [7...] data.

Every frame goes through `Transport.transact`, which asks the domain's write gate first: reads always pass,
writes only to the registers and values the gate allows. Only 64-byte frames are ever sent (an older Pulsar
protocol with 17-byte frames is said to lock these dongles up until replugged).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from ...domain.errors import MouseAsleep, NoAnswer, NotSupported
from ...domain.gate import write_verdict
from ...domain.link import Link

STATUS_ANSWER, STATUS_WAITING, STATUS_NO_LINK = 0x01, 0x02, 0x05

# One request at a time, for every device of this process: a dongle has a single reply register, and
# Fusion and this process may both be talking to it.
lock = threading.RLock()


def frame(category: int, register: int, sub: int, profile: int = 0, payload: list[int] | None = None) -> list[int]:
    """A 64-byte request frame with its checksum."""
    f = [0] * 64
    f[1], f[2], f[3], f[6] = category, register, sub, profile
    for i, b in enumerate(payload or []):
        f[7 + i] = b
    total = sum(f[:62]) & 0xFFFF
    f[62], f[63] = total & 0xFF, total >> 8
    return f


class Transport:
    """One open HID handle (interface 3 of a dongle or a cabled mouse): requests, answers and the write gate."""

    def __init__(
        self,
        dev,
        link: Link,
        timeout: float = 3.0,
        poll: float = 0.015,
        write_gap: float = 0.03,
        busy_retry_delay: float = 0.25,
    ):
        self.dev = dev
        self.link = link  # what the gate checks writes against; set from the identification read
        self.timeout = timeout
        self.poll = poll
        self.write_gap = write_gap
        self.busy_retry_delay = busy_retry_delay
        self._last_write: float | None = None

    def _send(self, req: list[int]) -> None:
        self.dev.send_feature_report([0] + req)  # leading 0: the report has no ID

    def transact(
        self, req: list[int], timeout: float | None = None, accept: Callable[[list[int]], bool] | None = None
    ) -> list[int]:
        """Send one request and poll the shared reply register for its answer.

        `accept` narrows which answer counts as ours (an echoed stage, for example), so a stale answer of
        the previous request on the same register is not taken for this one.
        """
        if len(req) != 64:
            raise NotSupported("only 64-byte frames are sent")
        reason = write_verdict(req[1], req[2], req[7:], self.link)
        if reason:
            raise NotSupported(reason)
        is_write = not req[2] & 0x80
        if self._last_write is not None:  # right after a write's answer the dongle waits for its next slot
            wait = self.write_gap - (time.perf_counter() - self._last_write)  # monotonic ticks ~15.6 ms on Windows
            if wait > 0:
                time.sleep(wait)
            self._last_write = None
        self._send(req)
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        stale = resends = 0
        while time.monotonic() < deadline:
            data = list(self.dev.get_feature_report(0, 65))
            reply = data[1:] if len(data) == 65 else data  # Windows puts the (zero) report ID first
            if len(reply) >= 39:
                ours = reply[1] == req[1] and reply[2] == req[2] and (req[6] == 0 or reply[6] == req[6])
                if ours and (reply[0] != STATUS_ANSWER or accept is None or accept(reply)):
                    stale = 0
                    if reply[0] == STATUS_ANSWER:
                        if is_write:
                            self._last_write = time.perf_counter()
                        return reply
                    if reply[0] == STATUS_NO_LINK:
                        raise MouseAsleep("no radio link to the mouse")
                elif reply[0] == STATUS_ANSWER:
                    # Another request's finished answer: the dongle dropped ours. Send it again now and then.
                    stale += 1
                    if stale >= 10 and resends < 5:
                        self._send(req)
                        resends += 1
                        stale = 0
            if self.poll:
                time.sleep(self.poll)
        raise NoAnswer("the mouse did not answer")

    def read(
        self,
        category: int,
        register: int,
        sub: int,
        profile: int = 0,
        payload: list[int] | None = None,
        timeout: float | None = None,
        accept: Callable[[list[int]], bool] | None = None,
    ) -> list[int]:
        return self.transact(frame(category, register | 0x80, sub, profile, payload), timeout, accept)

    def write(
        self, category: int, register: int, sub: int, profile: int = 0, payload: list[int] | None = None
    ) -> list[int]:
        return self.transact(frame(category, register & 0x7F, sub, profile, payload))
