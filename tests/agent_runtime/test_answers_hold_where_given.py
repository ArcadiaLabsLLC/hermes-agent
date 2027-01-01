"""What a person's answer to an approval covers beyond the one call (``standing_answers``): their own chat, until its
mode is set again. Upstream's real gate and queue under a turn's own scopes; no model and no gateway is started."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from agent_runtime.turn_run.authority_policy import _attendance
from agent_runtime.chat_settings import SessionControlStore, session_approval_scope
from agent_runtime.vocabulary import LOCAL_CONSOLE
from approval import gate
from approval.prompt import request_elicitation_consent

REPO = Path(__file__).resolve().parents[2]
FLAGGED = "rm -rf /tmp/no-such-folder/x"


@pytest.fixture
def runs(tmp_path, monkeypatch):
    """``runs(answer, sent_as=, chat=, lead=, call=)``: whether the flagged call runs in a turn sent so; asked, the person
    gives *answer* (None: nobody should be asked). ``runs.offered``: what the last question offered beyond the call."""
    from agent_runtime.chat_turn.engine import run_context
    from agent_runtime.chat_settings import session_controls

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "store"))
    (tmp_path / "config.yaml").write_text("approvals: {mode: manual, timeout: 5}\n", encoding="utf-8")
    monkeypatch.setattr(run_context, "turn_requester", lambda: LOCAL_CONSOLE)
    spec = importlib.util.spec_from_file_location("_harness_answers", REPO / "plugins/eternia-harness/__init__.py")
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    plugin._put_eternias_rules_on_the_agents()
    answers = []

    def asked(chat, data, **how):
        session_controls._record_approval_deadline(chat, data, **{"expires": True, **how})
        runs.choices = [choice["id"] for choice in session_controls.pending_session_approvals(chat)[0]["choices"]]
        runs.offered = {word for word in ("session", "permanent") if data[f"allow_{word}"]}
        gate.resolve_gateway_approval(chat, answers.pop() or "deny")
        answers.append("asked")

    monkeypatch.setattr(session_controls, "_notify_root", asked)

    def flagged():
        return bool(gate.check_all_command_guards(FLAGGED, "local").get("approved"))

    def runs(answer=None, *, sent_as="mine", chat="c1", lead=None, call=flagged):
        answers[:] = [answer]
        run = {"no_person": False, **({"lead": lead} if lead else {})}
        with _attendance(None, sent_as, run), session_approval_scope(chat, requested_by_session=lead):
            ran = call()
        assert (answers == ["asked"]) == (answer is not None or not ran)
        return ran

    yield runs
    for chat in ("c1", "c2"):
        gate.clear_session(chat)


OTHERS = [("dispatch:1", "c2"), ("delivery:1", "c2"), ("sched:1", None), ("discussion:1", None)]


def test_an_answer_for_the_chat_holds_there_until_its_mode_is_set_again(runs):
    assert runs("session") and runs.offered == {"session"} and runs.choices == ["once", "session", "deny"]
    assert runs() and not runs(chat="c2")
    SessionControlStore().update("c1", "approval_mode", "manual")
    assert not runs()


@pytest.mark.parametrize("sent_as, lead", OTHERS)
def test_an_answer_for_the_chat_covers_only_what_the_person_sends_there(runs, sent_as, lead):
    assert runs("session")
    assert not runs(sent_as=sent_as, lead=lead) and runs.offered == set() and runs.choices == ["once", "deny"]
    assert runs("session", sent_as=sent_as, lead=lead)  # wider than offered: the one call
    assert not runs(sent_as=sent_as, lead=lead)


def test_an_answer_for_good_is_the_one_call(runs, tmp_path):
    before = (tmp_path / "config.yaml").read_bytes()
    assert runs("always") and not runs() and not runs(chat="c2")
    assert (tmp_path / "config.yaml").read_bytes() == before


def test_a_tool_servers_question_follows_the_same_rule(runs):
    def tool():
        return gate.is_approved("c1", "tool:x") or request_elicitation_consent(
            "Allow x?", "a tool server", remember_key="tool:x") == "accept"

    assert runs("always", call=tool) and runs.offered == {"session"} and not runs(call=tool)
    assert runs("session", call=tool) and runs(call=tool)
    assert not runs(call=tool, sent_as="dispatch:1", lead="c2") and runs.offered == set()


def test_a_saved_entry_that_names_no_place_does_not_count(runs, tmp_path, caplog):
    with (tmp_path / "config.yaml").open("a", encoding="utf-8") as config:
        config.write(f"command_allowlist: ['delete in root path', '{FLAGGED}']\n")
    assert not runs() and not runs()
    said = [record.getMessage() for record in caplog.records if "command_allowlist" in record.getMessage()]
    assert len(said) == 1 and said[0].startswith("2 saved") and "delete" not in said[0]
    assert gate.check_all_command_guards(FLAGGED, "local").get("approved")  # a plain hermes reads its list as before


@pytest.mark.parametrize("sent_as, lead", OTHERS[:2])
def test_a_chats_yolo_does_not_cover_what_another_agent_asks(runs, sent_as, lead):
    gate.enable_session_yolo("c1")
    assert runs() and not runs(sent_as=sent_as, lead=lead)
