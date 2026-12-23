"""An answer kept from an earlier run is never given for a file that has changed since: the bundle checks and the import
gates stand on it, and a stale answer would pass a bundle that misses a module."""

from __future__ import annotations

import json

import pytest

from scripts import bundle_profile_closure as closure
from scripts import kept_facts
from scripts.bundles.kept_reads import kept_reads

pytestmark = pytest.mark.gate


def test_an_edited_file_is_read_again_and_an_unchanged_one_is_not(tmp_path, monkeypatch):
    path, folder = tmp_path / "a.py", tmp_path / "kept"
    switches = "from agent_runtime.install_roots import runs_here\nif runs_here('off.b'):\n    import off.b\n"

    def names(text, module="pkg.a", switched_off=()):
        path.write_text(text, encoding="utf-8")
        with kept_reads(folder) as kept:
            rows = closure._parse_imports(path, module, False, switched_off)
        assert rows == list(plain(path, module, False, switched_off))
        return [row[0] for row in rows], kept.fresh

    plain = closure._parse_imports
    assert names("from . import b\n") == (["pkg", "pkg.b"], 1)
    assert names("from . import b\n") == (["pkg", "pkg.b"], 0)
    assert names("from . import c\n") == (["pkg", "pkg.c"], 1)
    assert names("from . import b\n", module="other.a") == (["other", "other.b"], 1)
    assert "off.b" in names(switches)[0]
    assert "off.b" not in names(switches, switched_off=("off",))[0]
    with closure.walking_for(["android_arm64"]):
        assert names("import sys\nif sys.platform == 'win32':\n    import winreg\n") == (["sys"], 1)
        assert names("import os\nif os.name == 'nt':\n    import winreg\n") == (["os"], 1)
        assert names("from . import b\n")[1] == 0  # asks no platform: one answer for all
    assert "winreg" in names("import sys\nif sys.platform == 'win32':\n    import winreg\n")[0]
    assert "winreg" in names("import os\nif os.name == 'nt':\n    import winreg\n")[0]
    assert closure._parse_imports is plain

    for store in folder.iterdir():
        store.write_text(json.dumps([1]), encoding="utf-8")
    assert names("from . import b\n")[1] == 1  # a broken store is an empty one
    monkeypatch.setattr(kept_facts.sys, "version", "another Python")
    assert names("from . import b\n")[1] == 1
