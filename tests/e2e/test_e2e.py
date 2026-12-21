"""End to end: the real plugin process (main.py) against a fake Stream Dock, with the simulated mouse.

scripts/exe_smoke.py runs the same scenario against the packaged PulsarMouse.exe.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "com.unotakashi.pulsarmouse."


def plugin_command(port: int) -> list[str]:
    """How to start the plugin; exe_smoke.py replaces this to start the exe instead."""
    return [
        sys.executable,
        "main.py",
        "-port",
        str(port),
        "-pluginUUID",
        "plugin-uuid",
        "-registerEvent",
        "registerPlugin",
        "-info",
        "{}",
    ]


async def scenario(command, cwd: Path) -> list[dict]:
    received: asyncio.Queue = asyncio.Queue()
    connected = asyncio.Event()
    holder: dict = {}

    async def handler(ws):
        holder["ws"] = ws
        holder["register"] = json.loads(await ws.recv())
        connected.set()
        async for message in ws:
            await received.put(json.loads(message))

    async def send(event, action, context, payload):
        await holder["ws"].send(
            json.dumps({"event": event, "action": PREFIX + action, "context": context, "payload": payload})
        )

    async def expect(predicate, timeout=10):
        async with asyncio.timeout(timeout):
            while True:
                message = await received.get()
                if predicate(message):
                    return message

    def image(context):
        return lambda m: m["event"] == "setImage" and m.get("context") == context

    async with websockets.serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        env = {**os.environ, "PULSAR_MOUSE_SIMULATOR": "1"}
        proc = subprocess.Popen(command(port), cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            async with asyncio.timeout(20):
                await connected.wait()
            assert holder["register"] == {"event": "registerPlugin", "uuid": "plugin-uuid"}

            await send("willAppear", "knob", "k", {"settings": {}, "controller": "Knob"})
            await expect(image("k"))  # the picture before or after the first reading
            await send("willAppear", "key", "y", {"settings": {"press": "next"}, "controller": "Keypad"})
            await expect(image("y"))

            # turn the knob: the simulated mouse moves from step 2 to 3; then press the key: 3 -> 4
            await send("dialRotate", "knob", "k", {"ticks": 1})
            await expect(image("k"))
            await asyncio.sleep(0.5)
            await send("keyUp", "key", "y", {"settings": {"press": "next"}})
            await expect(image("y"))
            await asyncio.sleep(0.5)
            await send("dialUp", "knob", "k", {})  # read again
            await asyncio.sleep(0.5)

            # the property inspector asks for the device list
            await send("sendToPlugin", "knob", "k", {"request": "listDevices"})
            listed = await expect(lambda m: m["event"] == "sendToPropertyInspector" and m.get("context") == "k")
            assert [d["name"] for d in listed["payload"]["devices"]] == ["X2H V3 (1K dongle)"]

            # a knob on the polling rate of that device, by its id: turn left, 1000 -> 500 Hz
            device = listed["payload"]["devices"][0]["id"]
            settings = {"control": "polling", "device": device}
            await send("willAppear", "knob", "p", {"settings": settings, "controller": "Knob"})
            await expect(image("p"))
            await asyncio.sleep(0.5)
            await send("dialRotate", "knob", "p", {"ticks": -1})
            await expect(image("p"))
            await asyncio.sleep(0.5)
            return []
        finally:
            if "ws" in holder:
                await holder["ws"].close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def run(command=plugin_command, cwd: Path = ROOT) -> None:
    asyncio.run(scenario(command, cwd))


def test_plugin_end_to_end():
    run()
