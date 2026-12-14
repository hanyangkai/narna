"""Multi-channel layer: adapter interface, registry and shared inbound pipeline.

Importing this package is cheap and cycle-free; adapters load lazily via `registry.ensure_loaded()`.
"""
