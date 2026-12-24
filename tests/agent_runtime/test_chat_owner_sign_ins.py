"""What a person saves in Eternia's Connections reaches the chats of every agent, and what the account folder holds goes on
answering. The serve runs on ``profiles/base`` and saves there; the chat owner it starts serves the whole account folder.
Real turns and picks on the owner; a loopback model notes the key."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agent_runtime.serve.lifecycle import owner_change
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_owner_turn_providers import _asked, _pick

pytestmark = pytest.mark.timeout(90)  # a real gateway start


def _started_by(monkeypatch, serve_home, *, eternias=True):
    """What the serve on ``serve_home`` tells the owner it starts of the sign-ins; this process then runs as that owner."""
    from hermes_cli import gateway_runtime
    from terminal_backends.local import gateway_child_env

    root, given = Path(os.environ["HERMES_HOME"]), {}
    with monkeypatch.context() as serve:
        serve.setenv("HERMES_HOME", str(serve_home))
        serve.setenv("HERMES_LAUNCHER_SPAWNED", "1" if eternias else "0")
        serve.setattr(gateway_runtime, "ensure_gateway_runtime",
                      lambda home, **_how: given.update(gateway_child_env(home, base=dict(os.environ))))
        serve.setattr(owner_change, "answering_owner", lambda _root: None)
        serve.setattr(owner_change, "_keep", lambda *_: None)
        owner_change.current_owner(root)
    told = given.get("HERMES_AUTH_HOME")
    monkeypatch.setenv("HERMES_AUTH_HOME", told) if told else monkeypatch.delenv("HERMES_AUTH_HOME", raising=False)
    return told


def _key(home, key):
    (home / ".env").write_text(f"DEEPSEEK_API_KEY={key}\n", encoding="utf-8")


def _sign_in(home, name):
    (home / "auth.json").write_text(json.dumps({"credential_pool": {"anthropic": [{
        "id": name, "label": name, "auth_type": "oauth", "priority": 0, "source": "manual", "access_token": f"old-{name}",
        "refresh_token": f"once-{name}", "expires_at_ms": 1700000000000}]}}), encoding="utf-8")


def _signed_in(home):
    """The access tokens of the sign-ins *home* itself holds."""
    held = json.loads((home / "auth.json").read_text(encoding="utf-8")) if (home / "auth.json").exists() else {}
    return [row["access_token"] for row in (held.get("credential_pool") or {}).get("anthropic") or ()]


def _told_in_a_terminal(monkeypatch):
    """The sign-in home each turn would give a command of its agent's terminal, under Eternia."""
    from agent_runtime.turn_run import operator_agent_build
    from terminal_backends.local import _make_run_env

    seen, build = [], operator_agent_build.build_agent

    def noted(*args, **kwargs):
        with monkeypatch.context() as under:
            under.setenv("HERMES_LAUNCHER_SPAWNED", "1")
            seen.append(_make_run_env({}).get("HERMES_AUTH_HOME"))
        return build(*args, **kwargs)

    monkeypatch.setattr(operator_agent_build, "build_agent", noted)
    return seen


@pytest.fixture
def account(persona_turns, monkeypatch):  # noqa: F811
    """``(authority, its keys, base, account folder)``: an agent on a profile of its own, whose model is DeepSeek's."""
    from hermes_cli.profiles import get_profile_dir

    authority, model, _persona = persona_turns
    root, base = Path(os.environ["HERMES_HOME"]), get_profile_dir("base")
    base.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HEAD_HOME", str(base))
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    (authority.home / "config.yaml").write_text(
        f"model:\n  provider: deepseek\n  default: deepseek-chat\n  base_url: {model.base_url}\n"
        "  context_length: 200000\nagent:\n  api_max_retries: 1\n", encoding="utf-8")
    yield authority, _asked(model), base, root
    for home in (base, root):
        for name in (".env", "auth.json"):
            (home / name).unlink(missing_ok=True)


# MUTATION: drop ``owner_told_of_sign_ins`` from ``current_owner`` and "connections" is refused: no key that works here.
# MUTATION: let ``_root_answers_for`` answer False and "account folder" is refused, which answered before.
# MUTATION: answer the bound home in ``provider_root_credential_file`` and the account folder's sign-in is none.
@pytest.mark.parametrize("saved, used", [(("base",), "base"), (("install",), "install"), (("base", "install"), "base")],
                         ids=["connections", "account folder", "both"])
def test_what_is_saved_for_the_account_reaches_an_agent_on_its_own_profile(account, monkeypatch, saved, used):
    """The key answers its turn, the sign-in its pick. That sign-in has run out: it is renewed once, in the store it came
    from and nowhere else, since a second copy would sign the person out."""
    from agent import anthropic_credentials

    authority, asked, base, root = account
    homes, spent, terminal = {"base": base, "install": root}, [], _told_in_a_terminal(monkeypatch)
    for name in saved:
        _key(homes[name], f"key-of-{name}")
        _sign_in(homes[name], name)

    def renew(refresh_token, **_how):
        spent.append(refresh_token)
        return {"access_token": "renewed", "refresh_token": "next", "expires_at_ms": 4102444800000}

    monkeypatch.setattr(anthropic_credentials, "refresh_anthropic_oauth_pure", renew)
    assert _started_by(monkeypatch, base) == str(base)
    turn = authority.turn("hello")
    assert (turn.outcome, set(asked)) == ("completed", {f"Bearer key-of-{used}"}), turn.events
    assert _pick(authority, turn.session_id, "anthropic", model="claude-sonnet-4-5")["provider"] == "anthropic"
    assert spent == [f"once-{used}"]
    assert {name: _signed_in(home) for name, home in homes.items()} == {
        name: ["renewed"] if name == used else [f"old-{name}"] if name in saved else [] for name in homes}
    assert terminal == [str(root)]  # what an agent's own ``hermes`` command was told before its owner was told anything


# MUTATION: answer in ``sign_ins_of_the_serve`` without asking who started this Hermes and the plain one gets base's key.
# MUTATION: let ``_root_answers_for`` answer True and the foreign home is given the account folder's.
@pytest.mark.parametrize("started", ["plain hermes", "another account's"])
def test_what_is_saved_elsewhere_stays_there(account, monkeypatch, tmp_path, started):
    authority, asked, base, root = account
    if started == "plain hermes":
        _key(base, "not-asked-for")
        assert _started_by(monkeypatch, base, eternias=False) is None
    else:  # a sign-in home that is no profile of this account's folder is asked alone
        _key(root, "not-asked-for")
        foreign = tmp_path / "another" / "profiles" / "base"
        foreign.mkdir(parents=True)
        monkeypatch.setenv("HERMES_AUTH_HOME", str(foreign))
    turn = authority.turn("hello")
    assert (turn.outcome, asked) == ("failed", [])
