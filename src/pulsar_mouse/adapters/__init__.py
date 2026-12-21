"""The adapters: everything that touches the outside world.

- `hid`: the wire protocol and the hidapi transport, implementing the application's gateway port
- `simulator`: simulated mice, dongles and cables behind the same HID backend shape
- `render`: the pictures (Pillow), from a plain view model
- `streamdock`: the Stream Dock plugin runtime, the knob and key controllers and their presenter
"""
