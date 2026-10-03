"""Domain-owned source adapters.

Everything that knows what a particular device's bytes *mean* lives here, never in
``guppi.kernel``.  Adding a source must touch only this package (and tests).
"""
