"""Shared test setup. Every list the tests load is FICTIONAL (tests/fixtures/):
invented placeholder entries only, never a real prohibition list."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from coleoid_publishing.grep import runner  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
LISTS_DIR = FIXTURES / "lists"
PRIVATE_FIXTURE = FIXTURES / "private_fictional.yaml"


@pytest.fixture(autouse=True)
def _fictional_lists(monkeypatch):
    """Every evaluate()/CLI call reads the fictional lists unless a test says otherwise."""
    monkeypatch.setenv(runner.ENV_LISTS_DIR, str(LISTS_DIR))
    monkeypatch.setenv(runner.ENV_PRIVATE_LIST, str(PRIVATE_FIXTURE))
