"""An agent's chat on the session owner asks the provider saved at the install, at the install's address with the
install's key, whatever entry of the same name its own profile holds. Real turns; two loopback models note who was
asked and with which key."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agent.credential_pool import PooledCredential
from agent_runtime.install_roots import process_home_scope
from hermes_cli.auth import write_credential_pool
from tests.agent_runtime.test_adopt_chat import older  # noqa: F401  (fixture)
from tests.agent_runtime.test_authority_turn_policy import _Model, persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_discussion_authority_members import mimi, table  # noqa: F401  (fixtures)
from tests.agent_runtime.test_unattended_approvals_on_the_owner import owner_client  # noqa: F401  (fixture)

pytestmark = pytest.mark.timeout(240)  # a real gateway start
CHOSEN = "model:\n  provider: custom:shared\n  default: my-model\n  context_length: 128000\n"


def _asked(model):
    """The key each question to *model* came with. Asking a server how large its model's context is, is none."""
    seen, handler = [], model.server.RequestHandlerClass
    answer = handler.do_POST

    def noted(self):
        if self.path.endswith("/chat/completions"):
            seen.append(self.headers.get("Authorization"))
        return answer(self)

    handler.do_POST = noted
    return seen


def _save(home, model, how, secret):
    """The provider ``shared`` in *home*'s config, its key kept *how*."""
    line = {"inline": f"    api_key: {secret}\n", "key_env": "    key_env: SHARED_KEY\n"}.get(how, "")
    config = home / "config.yaml"
    before = config.read_text(encoding="utf-8") if config.exists() else ""
    config.write_text(f"{before}providers:\n  shared:\n    base_url: {model.base_url}\n{line}", encoding="utf-8")
    if how == "key_env":
        (home / ".env").write_text(f"SHARED_KEY={secret}\n", encoding="utf-8")
    elif how == "pool":
        with process_home_scope(home):
            write_credential_pool("custom:shared", [PooledCredential(
                provider="custom:shared", id="k1", label="k1", auth_type="api_key", priority=0, source="manual",
                access_token=secret, base_url=model.base_url).to_dict()])


@pytest.fixture
def two(persona_turns):  # noqa: F811
    """``(authority, install's model, its keys, profile's keys, save)``: agent ``neko`` runs on ``custom:shared``."""
    authority, installs, _persona = persona_turns
    profiles = _Model()
    root = Path(os.environ["HERMES_HOME"])
    (authority.home / "config.yaml").write_text(CHOSEN, encoding="utf-8")

    def save(how, *, install=True, profile=True):
        if install:
            _save(root, installs, how, "installs-key")
        if profile:
            _save(authority.home, profiles, how, "profiles-key")

    yield authority, installs, _asked(installs), _asked(profiles), save
    profiles.server.shutdown()


# MUTATION: let the profile's entry win over the install's of the same name and every case asks the profile's address.
@pytest.mark.parametrize("how, own", [("inline", True), ("key_env", True), ("pool", True), ("inline", "copied")])
def test_the_installs_provider_is_asked_with_the_installs_key(two, how, own):
    """``copied``: the profile holds what copying an agent leaves in the copy's, the entry without its key."""
    from agent_runtime.agents.identity.persona_assignments.independent import _carried_model_config

    authority, model, installs, profiles, save = two
    save(how)
    if own == "copied":
        config, carried = authority.home / "config.yaml", _carried_model_config(authority.home)
        assert "api_key" not in carried["providers"]["shared"]
        config.write_text(json.dumps(carried), encoding="utf-8")
    turn = authority.turn("hello")
    assert (turn.outcome, installs, profiles) == ("completed", ["Bearer installs-key"] * len(installs), [])
    assert installs and model.requests[0]["model"] == "my-model"


def _pick(authority, chat, provider, **refused):
    async def pick():
        rpc, _ = await authority.client()
        held = await rpc("session.resume", session_id=chat)
        return await rpc("session.mutate", session_id=chat, request_id="pick", operation="model",
                         expected_revision=held["revision"], expected_generation=held["execution_generation"],
                         payload={"model": "picked", "provider": provider}, **refused)

    return authority.run(pick())


def test_a_model_picked_in_a_chat_is_the_installs_too(two):
    authority, model, installs, profiles, save = two
    save("inline")
    chat = authority.turn("hello").session_id
    _pick(authority, chat, "custom:shared")
    assert authority.turn("on the picked one", session_id=chat).outcome == "completed"
    assert model.requests[-1]["model"] == "picked" and set(installs) == {"Bearer installs-key"} and profiles == []


def test_a_provider_only_the_agents_profile_holds_cannot_be_picked(two):
    """Refused at the pick, by name; the chat goes on with what it had. The killing mutation is the one above."""
    authority, model, installs, profiles, save = two
    save("inline", profile=False)
    chat = authority.turn("hello").session_id
    with (authority.home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write(f"providers:\n  mine:\n    base_url: {model.base_url}\n    api_key: profiles-key\n")
    assert "Unknown provider 'custom:mine'" in str(_pick(authority, chat, "custom:mine", refused=True))
    assert authority.turn("on the old one", session_id=chat).outcome == "completed"
    assert set(installs) == {"Bearer installs-key"} and profiles == []


# MUTATION: let ``filled_from_the_install`` answer the profile's config as it is and the four cases below fail.
def test_a_fallback_answers_when_the_first_model_cannot(two):
    authority, _model, installs, _profiles, save = two
    save("inline", profile=False)
    root = Path(os.environ["HERMES_HOME"]) / "config.yaml"
    root.write_text(root.read_text(encoding="utf-8") + "  down:\n    base_url: http://127.0.0.1:9/v1\n    api_key: k\n",
                    encoding="utf-8")
    (authority.home / "config.yaml").write_text(
        CHOSEN.replace("custom:shared", "custom:down") + "agent:\n  api_max_retries: 1\n"
        "fallback_providers:\n  - {provider: 'custom:shared', model: second}\n", encoding="utf-8")
    assert authority.turn("hello").outcome == "completed" and set(installs) == {"Bearer installs-key"}


def _chosen_at_the_install(model, *homes):
    _save(Path(os.environ["HERMES_HOME"]), model, "inline", "installs-key")
    for home in homes:
        (home / "config.yaml").write_text(CHOSEN, encoding="utf-8")
    return _asked(model)


def test_a_schedules_turn_asks_it(owner_client):  # noqa: F811
    authority, model = owner_client
    keys = _chosen_at_the_install(model, authority.home)
    authority.send("sched:s:1")
    assert {body["model"] for body in model.requests} == {"my-model"} and set(keys) == {"Bearer installs-key"}


def test_a_discussion_member_asks_it(table):  # noqa: F811
    from hermes_cli.profiles import get_profile_dir

    keys = _chosen_at_the_install(table.model, get_profile_dir("neko"), get_profile_dir("mimi"))
    table.model.script = [{"text": "Neko says A"}, {"text": "Mimi agrees"}]
    table.open("pick one")
    assert table.finished() == ["settled"] * 2 and table.said() == ["Neko says A", "Mimi agrees"]
    assert {body["model"] for body in table.model.requests} == {"my-model"} and set(keys) == {"Bearer installs-key"}


def test_a_chat_brought_over_asks_it(persona_turns, older):  # noqa: F811
    from agent_runtime.chats import adopt_chat
    from gateway.owner_identity import host_owner_subject

    authority, model, _persona = persona_turns
    keys = _chosen_at_the_install(model, authority.home)
    chat = older[1][0]
    assert adopt_chat(authority.home, chat)
    authority.identity = {"provider": "local", "user_id": host_owner_subject()}
    assert authority.turn("what was it?", session_id=chat).outcome == "completed"
    assert "remember the lighthouse" in str(model.requests[-1]["messages"]) and set(keys) == {"Bearer installs-key"}


def test_a_provider_only_the_agents_profile_holds_is_not_one(two):
    authority, _model, installs, profiles, save = two
    save("inline", install=False)
    assert authority.turn("hello").outcome == "failed"
    assert installs == profiles == []
