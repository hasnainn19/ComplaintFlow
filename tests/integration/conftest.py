"""Shared setup for integration tests."""

import os

# Testcontainers' cleanup container ("Ryuk") cannot be reached on Docker Desktop for Windows.
# Each test stops its own containers when it finishes, so it is not needed.
# This must run before testcontainers is imported, which is why it lives in conftest.py.
os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
