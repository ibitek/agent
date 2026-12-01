"""Shared pytest configuration.

``pyproject.toml`` already sets ``pythonpath = ["src"]``; this module also makes
the test helpers importable regardless of how pytest was invoked.
"""

from __future__ import annotations

import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
SRC_DIR = TESTS_DIR.parent / "src"

for path in (str(TESTS_DIR), str(SRC_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)


import pytest


@pytest.fixture(autouse=True)
def _fresh_routing_caches():
    """Routing settings and catalogs are memoised per process; tests must not share them."""
    from synvio.cloud import model_roles, model_router, routing_settings
    model_roles._scores_memo.update(at=0.0, value={})
    routing_settings._memo.update(at=0.0, value=None)
    model_router._memo.update(at=0.0, routes=None)
    model_router._entries_memo.update(key=None, value=None)
    yield
    routing_settings._memo.update(at=0.0, value=None)
