# The Pulsar Fusion 1.0.5.4 protocol

This is what `src/pulsar_mouse/` speaks (the tables and rules in `domain/`, the wire in `adapters/hid/`): the protocol of Pulsar Fusion 1.0.5.4, as reverse engineered by
[AnyByte/XliteMouseControl](https://github.com/AnyByte/XliteMouseControl) (MIT). The sources are its Swift
files: `Sources/Dongle.swift` (transport, discovery), `Sources/MouseState.swift` (registers, reads, writes,
read-back), `Sources/TrustGate.swift` (the write allowlist and its rules), `Sources/Models.swift` (models,
dongles, polling rates, lift-off encodings), `Sources/Diagnostics.swift` (the firmware read) and
`Sources/UI/SettingsViews.swift` (the values Fusion offers). No code was copied.

**Checked** below means read on a real Pulsar X2H V3 (PID `0x3403`) behind a 1K dongle (`3710:5402`) by this
project, with the values seen. XliteMouseControl tested its writes on an Xlite v4; this project has tested
four writes on the X2H V3 from the Stream Dock knob, each read back afterwards: the active DPI step
(`05/01/02`), the polling rate (`01/09/02`), the debounce time (`04/03/03`) and the low-power threshold
(`08/08/02`). Every other write is implemented from the source and the simulator only (see
[Untested on hardware](#untested-on-hardware)).

## Devices and transport

| USB PID | Device |
|---|---|
| `0x5402` | 1K dongle (up to 1000 Hz). *Checked*: product string "1K Dongle", no serial number. |
| `0x5403` | 8K dongle with a status LED (up to 8000 Hz, register `08/09`) |
| `0x5404` | 8K dongle without the LED |
| `0x1401`-`0x1404`, `0x3401`-`0x3413` | a mouse on its own USB cable (the cable PID is the model PID, table below) |

All have vendor ID `0x3710`. Every device exposes several HID interfaces; requests go to **interface 3**
(vendor usage page `0xFFFF`). Interface 2 has the same descriptor but does not take requests (requests to it
made reads on 3 flaky, per XliteMouseControl), so it is never opened. *Checked*: on Windows the 1K dongle
lists interfaces 0-3, interface 1 with five collections, and interface 3 with one (usage page `0xFFFF`,
usage 1).

Only the PIDs above are opened. Pulsar's newer line (CrazyLight, eS, signature and collab mice; PIDs such as
`0x3414`, `0x3415`, `0x3501`-`0x3519`, `0x5406`, `0x5501`, `0x7501`, `0x9601`) speaks another protocol, and a
17-byte frame of an older Pulsar protocol is reported to lock these dongles up until replugged: only the
64-byte frames below are ever sent.

- Each request is a **64-byte feature report without a report ID** (`SetFeature`), and the answer is read
  with `GetFeature` on report 0. With hidapi on Windows both carry a leading zero report-ID byte (65 bytes).
- A dongle has a single reply register shared by every program talking to it (Fusion included). Send one
  request at a time (the library holds one process-wide lock) and poll for the answer.
- After a write's answer, wait **30 ms** before the next request; otherwise it waits for the dongle's next
  slot (about 230 ms).

### Request frame

| Byte | Meaning |
|---|---|
| 0 | `0x00` |
| 1 | category |
| 2 | register; bit 7 set (`| 0x80`) = read, clear = write |
| 3 | sub / length |
| 6 | profile (`0` = global) |
| 7 ... | payload |
| 62..63 | checksum: sum of bytes 0..61, 16 bit, little endian |

### Reply

| Byte | Meaning |
|---|---|
| 0 | status: `0x01` answer, `0x02` waiting for the mouse (keep polling), `0x05` no radio link (the mouse sleeps, is off, or is on its cable) |
| 1..2 | the request's category and register, echoed |
| 3 | sub (sometimes another value: `07` for the profile list) |
| 6 | a value (battery, charging, profile count) or the profile echoed |
| 7 ... | data |

Poll `GetFeature` every ~15 ms until the reply echoes the request's category and register (and, for a request
with a profile, the profile) with status `0x01`; status `0x05` ends the request (asleep). Give up after 3 s.
If the register keeps showing another request's finished answer (10 polls), the dongle dropped ours: send it
again (at most 5 times). Some reads differ only in a payload byte (the stage of a colour read); their answer
echoes it at `[7]`, which tells ours from the previous one.

## Discovery and identity

1. List the HID devices of vendor `0x3710`; keep the PIDs above on interface 3.
2. A dongle: read `01/84/04` (answered by the dongle itself, also while the mouse sleeps). The mouse PID is
   at `[8..9]`. An answer of `0` (no mouse paired, or a transient zero) is asked twice more, as Fusion does.
   A cable is its own mouse: its PID is the model PID, nothing is asked.
3. **A mouse on its cable switches its radio off**: its dongle, if plugged in too, answers every request but
   `01/84` with `0x05`. The library merges a cabled mouse with the one dongle that reports its PID and talks
   over the cable (with two such dongles it does not guess and lists all three).
4. Each operation opens the device afresh, reads `01/84` again and refuses to write when another mouse
   answers than the one discovered.

Device ids (`<link PID>-<mouse PID>-<suffix>`, e.g. `5402-3403-pf7866c94c9`) and how a saved id finds its
device again are described in `src/pulsar_mouse/domain/devices.py`.

## Models

From Fusion 1.0.5.4's model list (XliteMouseControl `Models.swift`). Only these mice are ever written.

| PID | Model | DPI | DPI step | Battery | Lift-off | Buttons |
|---|---|---|---|---|---|---|
| `0x1401` | Xlite V3 Wired | 50-26000 | 50 | no | 1 / 2 mm (`mm`) | 1-5, DPI |
| `0x1402` | X2 V2 Wired | 50-26000 | 50 | no | 1 / 2 mm (`mm`) | 1-5, DPI |
| `0x1403` | X2H Wired | 50-26000 | 50 | no | 1 / 2 mm (`mm`) | 1-5, DPI |
| `0x1404` | X2A Wired | 50-26000 | 50 | no | 1 / 2 mm (`mm`) | 1-7, DPI |
| `0x3401` | Xlite v4 (tested by XliteMouseControl) | 50-32000 | 10 | yes | 0.7 / 1 / 2 mm (`tenths`) | 1-5, DPI |
| `0x3402` | X2 V3 | 50-32000 | 10 | yes | 0.7 / 1 / 2 mm (`tenths`) | 1-5, DPI |
| `0x3403` | X2H V3 (*checked* here) | 50-32000 | 10 | yes | 0.7 / 1 / 2 mm (`tenths`) | 1-5, DPI |
| `0x3404` | X2A V3 | 50-32000 | 10 | yes | 0.7 / 1 / 2 mm (`tenths`) | 1-7, DPI |
| `0x3409` | X3 | 50-32000 | 10 | yes | 0.7 / 1 / 2 mm (`tenths`) | 1-5, DPI |
| `0x3410` | X3 LHD | 50-32000 | 10 | yes | 0.7 / 1 / 2 mm (`tenths`) | 1-5, DPI |
| `0x3413` | Feinmann F01 | 50-32000 | 10 | yes | 0.7 / 1 / 2 mm (`tenths`) | 1-5, DPI |

Button ids: `01` left, `02` right, `03` middle, `04` back, `05` forward, `06` / `07` the X2A's right side
buttons, `0B` the DPI button (buttons are not written by this project).

| Connection | Polling rates (code) |
|---|---|
| cable, 1K dongle | 125 (`01`), 250 (`02`), 500 (`04`), 1000 Hz (`08`) |
| 8K dongles | also 2000 (`10`), 4000 (`20`), 8000 Hz (`40`) |

## Registers read

`p` = the profile (1-based) in byte 6. Values are at the reply bytes given.

| Request | Answer | Notes | Checked (X2H V3) |
|---|---|---|---|
| `01/84/04` | mouse PID `[8..9]` LE (`[6..7]` = vendor ID) | dongle-local | `03 34` = `0x3403` |
| `01/87/04` | four bytes `[6..9]` | reported as the firmware by XliteMouseControl's diagnostics; meaning not decoded | `12 10 00 00` |
| `08/81/01` | battery percent `[6]` (cap at 100) | battery models only | 14 % |
| `08/83/01` | charging `[6]` (non-zero) | battery models only; a missed answer counts as not charging | 0 |
| `02/86/01` | active profile `[7]`, or `[6]` when `[7]` is 0 | 1..6, else a bad reply | `[6]` = 1, `[7]` = 0 |
| `02/82/10` | profile count `[6]`, then ids 1..n at `[7...]` | another shape counts as 5 profiles | 6 (`06 01 02 03 04 05 06`) |
| `05/84/15`, p | DPI table `[7..38]` (below) | | 3 steps 400 / 800 / 1600, active 1 |
| `07/82/03`, p | lift-off mode `[7]`, value `[8]` (below) | | `02 0a` = 1.0 mm |
| `01/89/02` | polling code `[7]` | | `08` = 1000 Hz |
| `07/84/02` | angle snapping `[7]` (non-zero = on) | | off |
| `07/83/02` | ripple control `[7]` | | off |
| `07/85/02` | motion sync `[7]` | | off |
| `04/83/03` | debounce ms `[7]` | | 3 ms |
| `08/85/03` | sleep timer seconds `[7..8]` LE | battery models only | 30 s |
| `08/88/02` | low-power threshold percent `[7]` | battery models only | 10 % |
| `08/89/02`, active p | status LED mode `[7]`: 1 connection status, 2 battery warning only | 5403 only; read under the mouse's active profile, 1 s timeout, a missed answer is a gap | (no LED on 5402) |
| `03/83/03`, p, payload `[01]` | LED brightness `[8]` (0-255) | | 255 |
| `03/84/0F`, p, payload `[01]` | LED effect `[8]` (0 off, 1 steady, 2 breathing), breathing speed `[11]` (0-100) | | effect 0, speed 0 |
| `05/85/05`, p, payload `[stage]` | the stage's LED colour RGB `[8..10]`, the stage echoed at `[7]` | | 1: `0a 0a dc`, 2: `00 00 dc`, 3: `0a c8 0a` |

### DPI table (bytes 7..38 of `05/84`; the payload of the `05/04` write)

| Offset | Meaning |
|---|---|
| 0 | active step (1-based; may be out of range after an interrupted write: clamp it and set it again with `05/01/02` on the next DPI write) |
| 1 | number of steps (1..6) |
| 2 + 5·i | step index (1-based) |
| 3 + 5·i, 4 + 5·i | X DPI, little endian |
| 5 + 5·i, 6 + 5·i | Y DPI, little endian (Fusion may store X and Y apart) |

*Checked*: `01 03 | 01 90 01 90 01 | 02 20 03 20 03 | 03 40 06 40 06` (the bytes after the last step are
left-overs of earlier answers in the shared register and mean nothing).

### Lift-off (`07/82` answer, `07/02` payload)

| Kind (models) | Distance | Write payload `[7] [8]` | Answer `[7] [8]` |
|---|---|---|---|
| `tenths` (wireless V3 / v4) | 0.7 / 1 / 2 mm | `02 07` / `02 0a` / `02 14` | the same bytes |
| `mm` (wired 14xx) | 1 mm | `01 00` | mode `[7]` = 0 |
| `mm` (wired 14xx) | 2 mm | `01 01` | mode `[7]` = 1 |

On a `tenths` mouse any answer but mode 2 is a layout not known (never taken for 1 mm), and a write is
verified against the exact bytes written. On an `mm` mouse the answer's mode decodes to 1 or 2 mm.

## Registers written

Each write is checked first by the write gate (`src/pulsar_mouse/domain/gate.py`, XliteMouseControl's
`writeVerdict`) and by its plan (`domain/writes.py`: the value ranges); the application then writes, reads
everything back and checks the value stuck. A value the mouse already has is not written again. The setter
column names the methods of `pulsar_mouse.Mouse`.

| Request | Payload | Setter | Rules |
|---|---|---|---|
| `05/01/02`, p | `[step]` | `set_active_step` | 1..number of steps; *tested* on the X2H V3 |
| `02/06/01`, profile byte = new profile | none | `set_active_profile` | 1..profile count |
| `05/04/21`, p | the DPI table | `set_dpi`, `set_dpi_steps` | 1..6 steps; new values in the model's range and a multiple of its DPI step (values already on the mouse may stay); a step whose X stays keeps its Y; then `05/01/02` sets the active step on its own (the table's byte is not always taken) |
| `01/09/02` | `[code]` | `set_polling_rate` | a code of the connection (table above); *tested* on the X2H V3 (125-1000 Hz, 1K dongle) |
| `07/02/03`, p | `[mode, value]` | `set_lift_off` | an encoding of the model's kind (table above) |
| `07/04/02`, `07/03/02`, `07/05/02` | `[0 or 1]` | `set_angle_snap`, `set_ripple`, `set_motion_sync` | |
| `04/03/03` | `[ms]` | `set_debounce` | 0..15 ms (Fusion's range); 0..20 on the tested Xlite v4; *tested* on the X2H V3 (2-5 ms) |
| `08/05/03` | `[seconds LE]` | `set_sleep_timer` | 30..900 s; battery models only |
| `08/08/02` | `[percent]` | `set_low_power` | 0..100; battery models only; *tested* on the X2H V3 (10 -> 15 %) |
| `03/04/0F`, p | `[01, effect, 00, 00, speed]` | `set_led_effect` | effect 0..2, speed 0..100; breathing with speed 0 gets 50; an effect on brightness 0 also sets brightness 128 |
| `03/03/03`, p | `[01, brightness]` | `set_led_brightness` | 0..255 |
| `05/05/05`, p | `[stage, R, G, B]` | `set_led_color` | every stage is written, read back, and the ones that did not take are written once more |
| `08/09/02`, the mouse's active profile | `[mode]` | `set_dongle_led` | 1 or 2; the 5403 only |

Fusion's other write registers (`04/01` button bindings, `06/03`-`06/06` macros) are allowed by
XliteMouseControl's gate but **not written by this project**. The factory reset (`01/0C`), the profile reset
(`02/05`) and the unused `05/02` are never written. Mice not in the model table (including a dongle with no
mouse paired) are never written.

## Untested on hardware

Implemented from XliteMouseControl and covered by the simulator, but not yet tried by this project on a real
mouse: every write except the active DPI step, the polling rate, the debounce time and the low-power
threshold, all 8K dongle behaviour (8000 Hz, the status LED), cabled
mice, the wired 14xx models (`mm` lift-off, 26000 DPI, no battery), and the cable / dongle merge.
Reports are welcome (see CONTRIBUTING.md).
