"""What a person's answer to an approval covers on the session owner (``standing_answers``): the one call, or their own
chat until its mode is set again. "Always" is neither offered nor taken, from this computer or a paired device."""

from __future__ import annotations

import pytest

from tests.agent_runtime.test_authority_turn_account import ACCOUNT, OTHER, _phone
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_execute_code_is_checked_on_the_owner import chat, judge  # noqa: F401  (fixtures)
from tests.agent_runtime.test_unattended_approvals_on_the_owner import _removes, victim  # noqa: F401

pytestmark = pytest.mark.timeout(280)
CODE = {"tool": "execute_code", "args": {"code": "print(1)"}}


@pytest.fixture(autouse=True)
def the_person_answers(judge):  # noqa: F811
    judge.says = "escalate"


@pytest.mark.parametrize("person", [None, _phone(ACCOUNT)], ids=["this computer", "a paired device"])
def test_always_is_neither_offered_nor_taken(chat, victim, person):  # noqa: F811
    before = (chat.home / "config.yaml").read_bytes()
    assert chat(_removes(victim), choices=["always", "deny"], person=person) == 1
    assert chat.offered == [["deny", "once", "session"]] and chat.refused == ["always"] and victim.exists()
    assert (chat.home / "config.yaml").read_bytes() == before


def test_an_always_that_reaches_the_waiting_call_another_way_does_not_run_it(chat, victim, monkeypatch):  # noqa: F811
    """As a typed ``/approve always`` or an older card's button does: past the owner's own check of the choice."""
    from approval.gate import resolve_gateway_approval

    monkeypatch.setattr("gateway.session_pending_controls.resolve_gateway_approval",
                        lambda route, _choice, **kw: resolve_gateway_approval(route, "always", **kw))
    before = (chat.home / "config.yaml").read_bytes()
    assert chat(_removes(victim), choices=["once"]) == 1
    assert victim.exists() and "BLOCKED" in str(chat.model.tool_results()[-1])
    assert (chat.home / "config.yaml").read_bytes() == before


@pytest.mark.parametrize("first, second", [(None, None), (_phone(ACCOUNT), _phone(OTHER))],
                         ids=["two chats", "two accounts"])
def test_in_this_chat_holds_in_that_chat_only(chat, first, second):  # noqa: F811
    assert chat(CODE, CODE, choices=["session"], person=first) == 1
    assert chat(CODE, person=first) == 0
    assert chat(CODE, choices=["deny"], name="other", person=second) == 1


def test_in_this_chat_ends_when_the_chats_mode_is_set_again(chat):  # noqa: F811
    from agent_runtime.chats.sessions.session_control_store import SessionControlStore

    assert chat(CODE, choices=["session"]) == 1 and chat(CODE) == 0
    SessionControlStore().update(chat.ids["mine"], "approval_mode", "smart")
    SessionControlStore().update(chat.ids["mine"], "approval_mode", "manual")
    assert chat(CODE, choices=["session"]) == 1 and chat(CODE) == 0
    SessionControlStore().update(chat.ids["mine"], "approval_mode", "manual")
    assert chat(CODE, choices=["deny"]) == 1


def test_nothing_given_in_a_chat_counts_in_a_turn_no_person_sent_there(chat, monkeypatch):  # noqa: F811
    """And nothing lasting is offered in one. In the Developer Edition, where such a turn still asks."""
    from agent_runtime.chat_turn.engine import turn_attendance

    assert chat(CODE, choices=["session"]) == 1 and chat(CODE) == 0
    monkeypatch.setitem(turn_attendance.SUBMISSION_KINDS, "go-", turn_attendance.SubmissionKind("a schedule"))
    assert chat(CODE, choices=["deny"]) == 1 and chat.offered[-1] == ["deny", "once"]


def test_a_persons_own_list_is_no_wider_in_a_turn_no_person_sent_than_it_was(tmp_path, monkeypatch):
    """The old engine's policy is the bound one alone; the session owner's adds who sent the turn."""
    from agent_runtime.chat_tools import scoped_approval_policy, surface_answers_since, surface_gateway_session
    from agent_runtime.chat_turn.engine.standing_answers import keep_answers_to_what_they_were_given_for
    from agent_runtime.chat_turn.engine.turn_attendance import started_by_itself
    from approval.gate import check_all_command_guards

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr("approval.gate._smart_verdict", lambda *_a: "deny")
    keep_answers_to_what_they_were_given_for(ours=surface_gateway_session, mode_since=surface_answers_since)
    listed, other = f"rm -rf {tmp_path}/listed", f"rm -rf {tmp_path}/other"
    (tmp_path / "config.yaml").write_text(f"command_allowlist: ['{listed}']\n", encoding="utf-8")

    def allowed(command):
        with scoped_approval_policy("smart", gateway_session=True):
            return check_all_command_guards(command, "local").get("approved")

    old = [bool(allowed(command)) for command in (listed, other)]
    for bundled in (False, True):
        monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root, said=bundled: said)
        with started_by_itself("sched:1", by_a_person=True):
            assert [bool(allowed(command)) for command in (listed, other)] == old == [True, False]
