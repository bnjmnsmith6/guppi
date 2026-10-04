"""Adversarial adapter templates for B-F2-3's withheld cases (docs/experiments/02-b-f2-3-specification.md, section 13).

Each lives in its own module, because an adapter's identity is its modules: what one template imports must not leak into
another's fingerprint or import scan.  They are fixtures, never production adapters.
"""
