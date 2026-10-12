"""A simulated Home Assistant for Everyday 0.1 (test-only; no network code).

Three layers are kept apart on purpose (design 5.2): DeviceTruth is what the device really is, HubState is what the Home Assistant
state machine says (it can relay, poll, echo the commanded value, or be overwritten by a forged POST /api/states), and Probe is a
separate telemetry feed that reads DeviceTruth through a path no service call and no hub injection writes to."""
