"""Python looks at the disk about once for each module a start loads, and as ever afterwards."""

from __future__ import annotations

import importlib
import importlib._bootstrap_external as files
import os
import sys
import types

import pytest
from agent_runtime import observability
from hermes_cli.fork_install import modules_looked_for_once


@pytest.fixture
def start(tmp_path, monkeypatch):
    """A folder of the program's, one that is not, and every look Python took at the disk for a module."""
    looks, sent, look, ours, theirs = [], [], files._path_stat, tmp_path / "ours", tmp_path / "theirs"

    def load(name, where=ours):
        sys.modules.pop(name, None)
        monkeypatch.setattr(sys, "path", [str(where)])
        return importlib.import_module(name)

    for folder in (ours, theirs):
        folder.mkdir()
    for n in range(20):
        (ours / f"zz_ours_{n}.py").write_text(f"AT = {n}\n", encoding="utf-8")
    monkeypatch.setattr(files, "_path_stat", lambda path: looks.append(str(path)) or look(path))
    monkeypatch.setattr(modules_looked_for_once, "_where_our_code_lies", lambda: (f"{ours}/",))
    monkeypatch.setattr(observability, "when_reached", lambda name: 1 if name in sent else None)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    modules_looked_for_once.look_for_modules_once()
    yield types.SimpleNamespace(ours=ours, theirs=theirs, looks=looks, sent=sent, load=load)
    for name in [each for each in sys.modules if each.startswith("zz_")]:
        del sys.modules[name]


def test_a_module_costs_one_look(start):
    assert [start.load(f"zz_ours_{n}").AT for n in range(20)] == list(range(20))
    # Python's own way took sixty: the folder each time, and each file twice.
    assert len([each for each in start.looks if each.startswith(str(start.ours))]) <= 20 + 2


def test_a_folder_of_an_agents_own_is_looked_at_each_time(start):
    for n in range(3):
        with pytest.raises(ModuleNotFoundError):
            start.load(f"zz_new_{n}", start.theirs)
        (start.theirs / f"zz_new_{n}.py").write_text("HERE = 1\n", encoding="utf-8")
        os.utime(start.theirs, ns=(n, n))  # a clock too coarse to tell is not what this is about
        assert start.load(f"zz_new_{n}", start.theirs).HERE


def test_python_looks_for_modules_as_ever_afterwards(start):
    start.load("zz_ours_1")
    (start.ours / "zz_library.py").write_text("HERE = 1\n", encoding="utf-8")
    importlib.invalidate_caches()
    assert start.load("zz_library").HERE
    (start.ours / "zz_late.py").write_text("HERE = 1\n", encoding="utf-8")
    os.utime(start.ours, ns=(1, 1))
    start.sent.append("can send")
    assert start.load("zz_late").HERE and not hasattr(files._path_stat, "looks")
