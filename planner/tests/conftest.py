"""Shared test setup."""

import pytest


@pytest.fixture(autouse=True)
def _accept_every_build(monkeypatch):
    """Tests build different fixture networks into the same TripleTrail datasets one after the
    other, which the build guard (#431) would reject as clearly worse; its own tests pass their
    thresholds or clear RR_BUILD_FORCE."""
    monkeypatch.setenv("RR_BUILD_FORCE", "1")
