"""The domain: Pulsar mice, dongles, their settings and the rules for changing them. Pure Python, no I/O.

- `models`: the model, dongle and polling tables
- `link`: one connection (`Link`) and what may be done over it
- `codecs`: register encodings (lift-off, polling codes, the DPI table)
- `settings`: the typed reading (`Settings`, `Battery`)
- `devices`: connected devices, their stable ids, `resolve`, the cable / dongle merge
- `gate`: the write rules every frame passes
- `writes`: planning a change (validate, the writes to send, how to verify)
- `choices`: the values a control steps through
- `errors`: the exceptions
"""
