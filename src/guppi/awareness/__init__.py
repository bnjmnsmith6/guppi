"""GUPPI awareness, DI-1 / M1 (offline awareness): docs/integration/M1-AWARENESS-SPEC.md.

Offline and simulated only.  Reads synthetic, Home Assistant-shaped snapshots, recognizes devices with Device Intelligence's identity
reconciliation, and (in later PRs) replays reports into the existing evidence kernel and explains each answer as observed, inferred or
unknown.  Nothing here opens a connection, holds a credential, registers or approves anything in the kernel, or reaches Everyday, Home
Assistant or any device.  Passing its tests authorizes no real-world use.
"""
