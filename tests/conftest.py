"""Pytest configuration for mini-admin-dashboard tests."""

import sys
from pathlib import Path

# Add parent directory to sys.path so tests can import modules from repo root
sys.path.insert(0, str(Path(__file__).parent.parent))
