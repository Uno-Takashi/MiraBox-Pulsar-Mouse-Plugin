"""The application: use cases and ports. Depends only on the domain; reaches devices, time and threads
through the ports in `ports` (implemented by the adapters).

- `ports`: `MouseGateway` / `MouseSession` (devices), `Scheduler`, `TaskRunner`, `Log`
- `use_cases`: discover, find, read, change a setting (check, plan, write, read back, verify)
- `mouse`: `Mouse`, one device with every setter (what the library hands out)
- `monitor`: `MouseMonitor` / `MonitorRegistry`, the shared poller with serialised writes, and its `View`
"""
