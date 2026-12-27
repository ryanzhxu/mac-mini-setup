"""Pytest configuration for mini-admin-dashboard tests."""

import sys
from pathlib import Path

import pytest

# Add parent directory to sys.path so tests can import modules from repo root
sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def tmp_home(tmp_path):
    """A throwaway $HOME so tests never touch the real ~/.jobcost, ~/.jobstate, etc."""
    return tmp_path
