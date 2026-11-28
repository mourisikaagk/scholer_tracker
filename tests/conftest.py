"""Test configuration: the old fixture-based tests run in DEMO mode (no network).
Live-adapter tests parse saved snapshots, so they need no network either."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402


@pytest.fixture(autouse=True)
def _demo_mode_by_default(monkeypatch):
    monkeypatch.setattr(config, "SAFE_DEMO_MODE", True)
    yield
