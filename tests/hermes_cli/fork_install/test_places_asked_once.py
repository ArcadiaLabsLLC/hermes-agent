"""Where the program and the agents' homes really lie is asked once a start, and as ever afterwards."""

from __future__ import annotations

import os
import traceback
import types

import pytest
from agent_runtime import observability
from hermes_cli.fork_install import places_asked_once


@pytest.fixture
def start(tmp_path, monkeypatch):
    """A root with one agent, a start that holds its places, and how often Python's own function was asked."""
    asked, real, sent = [], os.path.realpath, []
    home = tmp_path / "root" / "profiles" / "ada"
    home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(home))

    def counted(path, **how):
        if not any(each.filename.endswith("home_io_guard.py") for each in traceback.extract_stack()):  # the tests' own
            asked.append(str(path))
        return real(path, **how)

    monkeypatch.setattr(os.path, "realpath", counted)
    monkeypatch.setattr(observability, "when_reached", lambda name: 1 if name in sent else None)
    places_asked_once.hold_places_for_the_start()
    return types.SimpleNamespace(home=home, root=tmp_path / "root", asked=asked, sent=sent)


def _lead_elsewhere(path, to):
    path.rename(path.with_name("moved"))
    to.mkdir()
    path.symlink_to(to)


def test_places_are_held_until_eternia_can_send(start, tmp_path):
    for _agent in range(40):
        assert start.home.resolve() == start.home and start.root.resolve() == start.root
        os.path.realpath(places_asked_once.__file__)
    places = [str(start.home), str(start.root), places_asked_once.__file__]
    assert all(start.asked.count(place) <= 1 for place in places)
    start.sent.append("can send")
    assert start.home.resolve() == start.home and not hasattr(os.path.realpath, "__wrapped__")


def test_a_home_that_leads_elsewhere_is_seen_at_once(start, tmp_path):
    assert start.home.resolve() == start.home
    _lead_elsewhere(start.home, tmp_path / "there")
    assert start.home.resolve() == tmp_path / "there"
    (tmp_path / "there").rename(tmp_path / "gone on")
    (tmp_path / "there").symlink_to(tmp_path / "gone on")
    assert start.home.resolve() == tmp_path / "gone on"


def test_only_fixed_places_are_held(start, tmp_path):
    store, deeper, coming = start.home / "state.db", start.home / "work" / "notes", start.root / "profiles" / "later"
    deeper.mkdir(parents=True)
    store.touch()
    for _time in range(5):
        assert [each.resolve() for each in (store, deeper, coming)] == [store, deeper, coming]
        with pytest.raises(FileNotFoundError):
            coming.resolve(strict=True)
    assert start.asked.count(str(store)) <= 1 and [start.asked.count(str(each)) for each in (deeper, coming)] == [5, 10]
    coming.symlink_to(deeper)
    assert coming.resolve(strict=True) == deeper
