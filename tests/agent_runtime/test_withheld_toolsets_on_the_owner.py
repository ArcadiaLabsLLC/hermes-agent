"""The bundled edition's switched-off toolsets on the session owner: not offered and not run, for every agent it builds,
unless a person granted one to that agent (owner ruling 2026-10-21; RT-BUNDLED-SHELL-FAMILY-IS-OFF-ON-THE-SESSION-OWNER).

The turns are real ones on a sessions-only gateway with a scripted model. The edition is faked at the build stamp's
predicate, as ``test_bundled_toolsets`` does; the real bundle is run by its own lane."""

from __future__ import annotations

import json

import pytest

from agent_runtime.chat_tools.bundled_toolsets import write_approval
from agent_runtime.install_roots import installed_profile, withheld_toolsets
from agent_runtime.install_roots.withheld_toolsets import SHELL_FAMILY
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_discussion_runtime import wait_until

pytestmark = pytest.mark.timeout(90)
SHELL = {"terminal", "process_manage", "execute_code"}


@pytest.fixture
def edition(monkeypatch):
    def become(bundled):
        monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: bundled)

    become(True)
    return become


def _marker(tmp_path):
    return tmp_path / "ran", {"tool": "terminal", "args": {"command": f"touch {tmp_path / 'ran'}"}}


def test_a_chat_is_offered_no_shell_and_a_call_by_name_does_not_run(persona_turns, edition, tmp_path):  # noqa: F811
    authority, model, _persona = persona_turns
    ran, call = _marker(tmp_path)
    model.script = [call, {"text": "ok"}]
    assert authority.turn("hello").outcome == "completed"
    assert not SHELL & model.tools() and not SHELL & model.tools(1)
    assert not ran.exists() and "terminal" in str(model.tool_results())


def test_a_grant_is_one_agents_and_a_revoke_holds_from_the_next_turn(persona_turns, edition, tmp_path):  # noqa: F811
    authority, model, _persona = persona_turns
    chat = authority.turn("hello").session_id
    write_approval(authority.home, "terminal", mode="grant")
    ran, call = _marker(tmp_path)
    model.script = [call, {"text": "ok"}]
    authority.turn("again", session_id=chat)
    assert "terminal" in model.tools(-1) and "execute_code" not in model.tools(-1) and ran.exists()
    write_approval(authority.home, "terminal", mode="revoke")
    authority.turn("once more", session_id=chat)
    assert "terminal" not in model.tools(-1)


@pytest.mark.parametrize("bundled", [False, True])
def test_a_toolset_switched_off_is_gone_from_every_chat(persona_turns, edition, bundled):  # noqa: F811
    """Killing mutation: answer the install's list alone in ``toolsets_withheld_from``."""
    authority, model, _persona = persona_turns
    edition(bundled)
    chats = [authority.turn("hello").session_id for _ in range(2)]
    assert "web_search" in model.tools(-1) and "read_file" in model.tools(-1)
    write_approval(authority.home, "web", mode="revoke")
    for chat in chats:
        model.script = [{"tool": "web_search", "args": {"query": "x"}}, {"text": "ok"}]
        authority.turn("again", session_id=chat)
        assert "web_search" not in model.tools(-1) and "read_file" in model.tools(-1)
        assert "does not exist in this session" in str(model.tool_results()[-1])
    write_approval(authority.home, "web", mode="grant")
    authority.turn("and back", session_id=chats[0])
    assert "web_search" in model.tools(-1)


def test_a_chat_the_developer_edition_gave_a_shell_has_none_in_the_bundled_one(persona_turns, edition):  # noqa: F811
    """One data folder, both editions: neither the kept agent nor the chat's pinned tools carry the shell over."""
    authority, model, _persona = persona_turns
    edition(False)
    chat = authority.turn("hello").session_id
    assert "terminal" in model.tools(-1)
    edition(True)
    authority.turn("again", session_id=chat)
    assert not SHELL & model.tools(-1)


def test_a_helper_gets_no_shell_its_parent_has_not(persona_turns, edition):  # noqa: F811
    authority, model, _persona = persona_turns
    model.script = [{"tool": "delegate_task", "args": {"goal": "look", "toolsets": ["terminal", "file"]}},
                    {"text": "helped"}, {"text": "ok"}]
    authority.turn("hello")
    wait_until(lambda: len(model.requests) >= 3, timeout=60)  # a helper may outlast its parent's turn
    assert all(not SHELL & model.tools(i) for i in range(len(model.requests)))


@pytest.mark.parametrize("asked", [None, [], ["memory"]])
def test_every_agent_built_in_the_home_is_built_without_them(tmp_path, monkeypatch, edition, asked):
    """A scheduled job's, a side question's, a room member's and a messaging chat's agent all come through here."""
    from tools.toolsets import _select_tool_names, session_disabled_toolsets

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    held = session_disabled_toolsets(asked, "cron", oneshot=True)
    assert set(SHELL_FAMILY) | set(asked or ()) <= set(held)
    assert not SHELL & set(_select_tool_names(["hermes-cli", "terminal"], held, True))
    write_approval(tmp_path, "terminal", mode="grant")
    assert "terminal" not in session_disabled_toolsets(asked, "cron")
    edition(False)
    assert not {"terminal", "browser"} & set(session_disabled_toolsets(asked, "cron") or ())


def test_what_cannot_be_read_is_off(tmp_path, monkeypatch, edition):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    write_approval(tmp_path, "terminal", mode="grant")
    record = tmp_path / "approvals" / "toolsets.json"
    record.write_text("{not json", encoding="utf-8")
    assert set(withheld_toolsets.toolsets_withheld_from(tmp_path)) == set(SHELL_FAMILY)
    edition(False)  # it may have said the shell is off
    assert set(withheld_toolsets.toolsets_withheld_from(tmp_path)) == set(SHELL_FAMILY)
    edition(True)
    record.write_text(json.dumps({"schema_version": 1, "approvals": [{"toolset": "terminal"}]}), encoding="utf-8")
    assert "terminal" in withheld_toolsets.toolsets_withheld_from(tmp_path)  # another form's
    record.write_text(json.dumps({"schema_version": 2, "approvals": [{"toolset": "terminal"}]}), encoding="utf-8")
    assert "terminal" not in withheld_toolsets.toolsets_withheld_from(tmp_path)

    def broken(_name):
        raise OSError("no profile")

    monkeypatch.setattr(withheld_toolsets, "_profile", broken)
    assert withheld_toolsets.toolsets_withheld_from(tmp_path) == SHELL_FAMILY


def test_the_list_held_without_the_profile_is_the_profiles_own():
    assert withheld_toolsets._profile(installed_profile.DESKTOP_PROFILE).disabled_toolsets == SHELL_FAMILY


def test_a_tree_that_cannot_say_what_it_is_withholds_them(tmp_path, monkeypatch):
    from pm.paths import install_stamp_path

    held = lambda: installed_profile.toolsets_withheld(tmp_path)  # noqa: E731
    assert not held()  # a plain copy of the source, as a ZIP leaves it
    (tmp_path / ".hermes_build_sha").write_text("a" * 40, encoding="utf-8")
    assert held()  # a packaged tree that lost its stamp
    (tmp_path / ".git").mkdir()
    assert not held()  # the Developer Edition
    stamp = install_stamp_path(tmp_path)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text("{torn", encoding="utf-8")
    assert held()
    stamp.write_text(json.dumps({"payload": "source"}), encoding="utf-8")
    assert not held()
    monkeypatch.setattr(installed_profile.sys, "platform", "android")
    stamp.unlink()
    assert held()  # a phone, whose bundle carries none
