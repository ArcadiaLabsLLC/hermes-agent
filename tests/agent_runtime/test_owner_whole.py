"""An owner says it has all of Eternia's part only when it does."""

import os

import gateway.run  # noqa: F401  -- Eternia's part goes on at once
import pytest
from gateway import control_socket
from hermes_constants import get_hermes_home

from agent_runtime.serve.lifecycle import owner_whole
from tests.agent_runtime.engine_packs import engines  # noqa: F401  (fixture)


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


def test_an_owner_says_the_engine_folder_it_uses_and_not_the_one_it_was_handed(owner, engines, monkeypatch):  # noqa: F811
    from agent_runtime.install_roots import engine_door
    from agent_runtime.providers import join_engine_packs

    used, handed = (engines.install("speech", {"w_engine.py": ""}, attempt) for attempt in ("1-ab", "2-cd"))
    damaged = engines.install("provider-vertex", {"w_vertex.py": ""})
    (damaged / "w_vertex.py").write_text("changed", encoding="utf-8")
    monkeypatch.setenv("HERMES_ENGINE_PACKS", os.pathsep.join(map(str, (used, damaged))))
    join_engine_packs()
    monkeypatch.setenv("HERMES_ENGINE_PACKS", str(handed))
    owner_whole.put_on_the_owner(lambda: None)

    def said():
        answer = control_socket.build_identify_payload()
        return answer[owner_whole.ENGINES], answer[owner_whole.PROBLEMS]

    assert said() == ({"speech": str(used), "provider-vertex": str(damaged)}, {})
    engine_door.check("provider-vertex")
    assert said() == ({"speech": str(used)}, {"provider-vertex": "damaged"})
