"""The original's questions about our own places: once a turn, once a question, or once a program, and no answer of another."""

from __future__ import annotations

from types import SimpleNamespace

from agent_runtime.serve.lifecycle import owner_folders
from gateway.session_policy import _TURN_PROFILE


def test_a_turn_looks_once_whose_home_it_is(tmp_path):
    asked = []
    constants = SimpleNamespace(profile_name_for_home=lambda path: asked.append(path) or (path.name if path and path.exists() else None))
    owner_folders._whose_home_once_a_turn(constants)
    owner_folders._whose_home_once_a_turn(constants)
    one, two, later = (tmp_path / name for name in ("one", "two", "later"))
    one.mkdir(), two.mkdir()
    for _turn in range(2):
        token = _TURN_PROFILE.set((object(), {}))
        try:
            assert [constants.profile_name_for_home(home) for home in (one, two) * 3] == ["one", "two"] * 3
        finally:
            _TURN_PROFILE.reset(token)
    assert asked == [one, two] * 2
    token = _TURN_PROFILE.set((object(), {}))
    try:  # a home made within the turn is known from then on
        assert constants.profile_name_for_home(later) is None and constants.profile_name_for_home(None) is None
        later.mkdir()
        assert constants.profile_name_for_home(later) == "later"
    finally:
        _TURN_PROFILE.reset(token)
    asked.clear()
    assert [constants.profile_name_for_home(one) for _ in range(2)] == ["one"] * 2 == [home.name for home in asked]  # no turn


def test_a_sign_in_is_looked_for_as_one_question():
    from agent_runtime.vocabulary import read_once

    looked = []
    toolsets = SimpleNamespace(_xai_credentials_present=lambda: all(
        read_once("where they lie", lambda: looked.append(1) or True) for _ in range(3)))
    owner_folders._look_for_a_sign_in_as_one_question(toolsets)
    owner_folders._look_for_a_sign_in_as_one_question(toolsets)
    assert toolsets._xai_credentials_present() and len(looked) == 1
    assert toolsets._xai_credentials_present() and len(looked) == 2


def test_where_the_programs_stamp_lies_is_worked_out_once(tmp_path, monkeypatch):
    from agent_runtime.agent_views.asked_once import _keep_the_programs_folder
    from pm import paths

    asked, real = [], paths.install_stamp_path
    real = getattr(real, "__wrapped__", real)
    kept = SimpleNamespace(repo_root=paths.repo_root, install_stamp_path=lambda root: asked.append(root) or real(root))
    kept.repo_root = getattr(kept.repo_root, "__wrapped__", kept.repo_root)
    _keep_the_programs_folder(kept)
    monkeypatch.delenv("HERMES_INSTALL_ROOT", raising=False)
    here = paths.repo_root()
    assert [kept.install_stamp_path(root) for root in (here, tmp_path) * 2] == [root / "install-stamp.json" for root in (here, tmp_path) * 2]
    assert asked == [here, tmp_path]
    monkeypatch.setenv("HERMES_INSTALL_ROOT", str(tmp_path / "sealed"))
    assert kept.install_stamp_path(str(here)) == tmp_path / "sealed" / "install-stamp.json"
