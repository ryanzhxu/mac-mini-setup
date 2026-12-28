"""Every plist we ship must parse with plistlib, not just with plutil.

watchdog.py reads installed plists with plistlib, which rejects things
`plutil -lint` accepts (a double hyphen inside an XML comment, for one).
"""
import pathlib
import plistlib

import pytest

PLISTS = sorted((pathlib.Path(__file__).resolve().parent.parent / "launchd").glob("*.plist"))


def test_plists_were_found():
    assert PLISTS


@pytest.mark.parametrize("path", PLISTS, ids=lambda p: p.name)
def test_plist_parses(path):
    with path.open("rb") as f:
        assert plistlib.load(f)["Label"] == path.stem
