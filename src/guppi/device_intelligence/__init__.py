"""GUPPI Device Intelligence, Experiment DI-0: offline only (docs/integration/DI-0-SPEC.md).

Discovers simulated devices from offline inventory fixtures, reconciles identities by provenance, researches simulated documentation
through a replay-only fetcher behind a simulated egress proxy, builds versioned evidence-backed Device Passports, and refuses every
stage transition that lacks a verified (simulated) approval.  Nothing here opens a network connection, runs a process, holds a real
credential, or reaches the evidence kernel, Everyday 0.1, Home Assistant or any device.
"""
