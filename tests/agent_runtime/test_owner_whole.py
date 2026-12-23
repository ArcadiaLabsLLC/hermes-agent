"""An owner says it has all of Eternia's part only when it does."""

import sys

import gateway.run  # noqa: F401  -- Eternia's part goes on at once
import pytest
from gateway import control_socket
from hermes_constants import get_hermes_home

from agent_runtime.serve.lifecycle import owner_whole


@pytest.fixture
def owner(monkeypatch, tmp_path):
    """The homes the plugin loaded in, and what the owner says."""
    loaded = []
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(control_socket, "build_identify_payload", lambda: {"hermes_home": str(tmp_path)})
    monkeypatch.setattr(owner_whole, "_lacks", ["nothing yet"])
    monkeypatch.setattr("agent_runtime.turn_run.authority_policy.harness_guard_loaded",
                        lambda: loaded and get_hermes_home() == tmp_path)
    return loaded, lambda: control_socket.build_identify_payload().get(owner_whole.WHOLE)


def test_an_owner_whose_plugin_failed_does_not_say_it_is_whole(owner):
    loaded, said = owner
    owner_whole.put_on_the_owner(lambda: None)  # another profile's registration
    assert said() is None
    loaded.append("main")
    assert said() is True


def test_an_owner_that_lacks_a_change_to_the_gateway_does_not_say_it_is_whole(owner):
    loaded, said = owner
    loaded.append("main")

    def fails():
        raise AttributeError("moved upstream")

    owner_whole.put_on_the_owner(lambda: None)
    owner_whole.put_on_the_owner(fails)
    assert said() is None


def test_an_owner_says_the_engine_folder_it_imports_from_and_not_the_one_it_was_handed(owner, monkeypatch, tmp_path):
    used, handed = (tmp_path / attempt / "site-packages" for attempt in ("speech-1", "speech-2"))
    for folder in (used, handed):
        folder.mkdir(parents=True)
        (folder.parent / "engine-pack.json").write_text('{"pack": "speech"}')
    monkeypatch.setattr(sys, "path", [*sys.path, str(used)])
    monkeypatch.setenv("HERMES_ENGINE_PACKS", str(handed))
    owner_whole.put_on_the_owner(lambda: None)
    assert control_socket.build_identify_payload()[owner_whole.ENGINES] == {"speech": str(used.resolve())}
