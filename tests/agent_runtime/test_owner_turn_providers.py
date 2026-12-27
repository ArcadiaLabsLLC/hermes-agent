"""An agent's chat on the session owner asks the provider saved at the install, at the install's address with the
install's key, whatever entry of the same name its own profile holds. Under Eternia an agent's own key comes first,
then Connections'. Real turns; two loopback models note who was asked and with which key."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agent.credential_pool import PooledCredential
from agent_runtime.install_roots import process_home_scope
from hermes_cli.auth import write_credential_pool
from hermes_cli.profiles import get_profile_dir
from tests.agent_runtime.test_adopt_chat import older  # noqa: F401  (fixture)
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.session_owner import _install, _Model, home_of
from tests.agent_runtime.test_discussion_authority_members import mimi, table  # noqa: F401  (fixtures)
from tests.agent_runtime.test_unattended_approvals_on_the_owner import owner_client  # noqa: F401  (fixture)

pytestmark = pytest.mark.timeout(90)  # a real gateway start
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
    profiles.close()


# MUTATION: let the profile's entry win over the install's of the same name and every case asks the profile's address.
@pytest.mark.parametrize("how, own", [("inline", True), ("key_env", True), ("pool", True), ("inline", "copied")])
def test_the_installs_provider_is_asked_with_the_installs_key(two, how, own, monkeypatch):
    """``copied``: the profile holds what copying an agent leaves in the copy's, the entry without its key. A key changed
    between two messages is used by the next. MUTATION: leave the key out of ``_agent_config_signature`` and the pool's
    old one is asked with again, red."""
    from agent_runtime.agent_lifecycle.independent import _carried_model_config

    authority, model, installs, profiles, save = two
    save(how)
    if own == "copied":
        config, carried = authority.home / "config.yaml", _carried_model_config(authority.home)
        assert "api_key" not in carried["providers"]["shared"]
        config.write_text(json.dumps(carried), encoding="utf-8")
    turn = authority.turn("hello")
    assert (turn.outcome, installs, profiles) == ("completed", ["Bearer installs-key"] * len(installs), [])
    assert installs and model.requests[0]["model"] == "my-model"

    installs.clear()
    for held in (Path(os.environ["HERMES_HOME"]) / name for name in ("config.yaml", ".env", "auth.json")):
        if held.exists():
            held.write_text(held.read_text(encoding="utf-8").replace("installs-key", "new-key"), encoding="utf-8")
    assert authority.turn("and again", session_id=turn.session_id).outcome == "completed"
    assert set(installs) == {"Bearer new-key"} and profiles == []
    if (how, own) == ("inline", True):  # once is enough
        _connections_comes_first(authority, turn.session_id, installs, profiles, monkeypatch)


def _connections_comes_first(authority, chat, installs, others, monkeypatch):
    """The same open chat, once Eternia's Connections (``profiles/base``) has the provider too: the agent's own key pays
    (owner 2026-12-26), and Connections' once the agent's entry has none. Then a new one, when the agent's own setup sends its
    model elsewhere. MUTATION: hold the homes for good (``provider_homes_held``) and the message goes where the one before went."""
    base = get_profile_dir("base")
    base.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HEAD_HOME", str(base))
    monkeypatch.setattr("agent_runtime.providers.homes.launcher_spawned", lambda _env: True)
    config = authority.home / "config.yaml"
    address = config.read_text(encoding="utf-8").split("base_url: ")[1].split()[0]
    (base / "config.yaml").write_text(
        f"providers:\n  shared:\n    base_url: {address}\n    api_key: connections-key\n", encoding="utf-8")
    installs.clear()
    try:
        assert authority.turn("and now", session_id=chat).outcome == "completed"
        assert installs == [] and set(others) == {"Bearer profiles-key"}
        others.clear()
        config.write_text(config.read_text(encoding="utf-8").replace("    api_key: profiles-key\n", ""), encoding="utf-8")
        assert authority.turn("without its key", session_id=chat).outcome == "completed"
        assert installs == [] and set(others) == {"Bearer connections-key"}
        others.clear()
        config.write_text(
            "model:\n  provider: deepseek\n  default: m\n  base_url: http://127.0.0.1:9/v1\n", encoding="utf-8")
        (base / ".env").write_text("DEEPSEEK_API_KEY=another-key\n", encoding="utf-8")
        refused = authority.turn("a new chat")
        assert installs == others == [] and "nothing was sent. Give this agent its own key for that address" in str(refused.events)
    finally:
        for name in ("config.yaml", ".env", "auth.json"):
            (base / name).unlink(missing_ok=True)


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


@pytest.fixture
def failing(persona_turns):  # noqa: F811
    """``(authority, spare, its keys, fail)``: the agent's model answers *status*; the install's list names ``spare``."""
    authority, spare, _persona = persona_turns
    first, root = _Model(), Path(os.environ["HERMES_HOME"]) / "config.yaml"

    def fail(status, own=""):
        before = root.read_text(encoding="utf-8") if root.exists() else ""
        root.write_text(f"{before}providers:\n  shared:\n    base_url: {first.base_url}\n    api_key: first-key\n"
                        f"  spare:\n    base_url: {spare.base_url}\n    api_key: spare-key\n"
                        "fallback_providers:\n  - {provider: 'custom:spare', model: installs}\n", encoding="utf-8")
        (authority.home / "config.yaml").write_text(f"{CHOSEN}agent:\n  api_max_retries: 1\n{own}", encoding="utf-8")
        first.script = [{"status": status, "text": "refused"}] * 4
        turn = authority.turn("hello")
        assert first.requests and turn.outcome == "completed", turn.events
        assert "'kind': 'fallback'" in str(turn.events)  # the chat says another model answered

    yield authority, spare, _asked(spare), fail
    first.close()


# MUTATION: do not call ``fall_back_as_the_install`` in the plugin and both cases fail.
@pytest.mark.parametrize("status", [401, 500])
def test_the_installs_fallback_answers_when_the_first_model_cannot(failing, status):
    _authority, spare, keys, fail = failing
    fail(status)
    assert {body["model"] for body in spare.requests} == {"installs"} and set(keys) == {"Bearer spare-key"}


def test_a_fallback_the_agents_profile_names_comes_before_the_installs(failing):
    """Mutation: in ``fall_back_as_the_install`` ask ``_the_installs`` first."""
    _authority, spare, keys, fail = failing
    fail(401, "fallback_providers:\n  - {provider: 'custom:spare', model: own}\n")
    assert {body["model"] for body in spare.requests} == {"own"} and set(keys) == {"Bearer spare-key"}


def test_a_plain_profile_has_no_fallback_of_the_installs(tmp_path, monkeypatch):
    """Mutation: read the install's list in ``_the_installs`` whatever the profile."""
    from agent_runtime.agents import fall_back_as_the_install
    from gateway.run_config_loaders import GatewayConfigLoadersMixin
    from hermes_cli.harness_parts.init_commands import init_harness_store
    from hermes_cli.profiles import create_profile, get_profile_dir

    root = _install(tmp_path, monkeypatch)
    (root / "config.yaml").write_text("fallback_providers: [{provider: openrouter, model: m}]\n", encoding="utf-8")
    init_harness_store()
    create_profile("mine", no_alias=True, no_skills=True)
    monkeypatch.setattr(GatewayConfigLoadersMixin, "_refresh_fallback_model",
                        GatewayConfigLoadersMixin._refresh_fallback_model)  # put back after the test
    fall_back_as_the_install()
    found = {}
    for name in ("base", "mine"):
        with process_home_scope(get_profile_dir(name)):
            found[name] = GatewayConfigLoadersMixin()._refresh_fallback_model()
    assert found == {"base": [{"provider": "openrouter", "model": "m"}], "mine": None}


# MUTATION: let ``filled_from_the_install`` answer the profile's config as it is and the three cases below fail.
def _chosen_at_the_install(model, *homes):
    _save(Path(os.environ["HERMES_HOME"]), model, "inline", "installs-key")
    for home in homes:
        (home / "config.yaml").write_text(CHOSEN, encoding="utf-8")
    return _asked(model)


def test_a_schedules_turn_asks_it(owner_client):  # noqa: F811
    authority, model = owner_client
    keys = _chosen_at_the_install(model, authority.home)
    authority.send("sched:s:1", authority.new_chat("s"))
    assert {body["model"] for body in model.requests} == {"my-model"} and set(keys) == {"Bearer installs-key"}


def test_a_discussion_member_asks_it(table):  # noqa: F811
    keys = _chosen_at_the_install(table.model, home_of("neko"), home_of("mimi"))
    table.model.script = [{"text": "Neko says A"}, {"text": "Mimi agrees"}]
    table.open("pick one")
    assert table.finished() == ["settled"] * 2 and table.said() == ["Neko says A", "Mimi agrees"]
    assert {body["model"] for body in table.model.requests} == {"my-model"} and set(keys) == {"Bearer installs-key"}


def test_a_chat_brought_over_asks_it(persona_turns, older):  # noqa: F811
    from agent_runtime.old_chats import adopt_chat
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
