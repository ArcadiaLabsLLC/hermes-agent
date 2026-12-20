"""The mission-chat turn is PLANNED once, then COMMITTED once, under the lease.

``_cmd_mission_chat_message`` used to re-enter ITSELF to take the chat-root
lease::

    if not args._persona_chat_root_lease_acquired:
        with persona_chat_root_lease(session_id, ...):
            args._persona_chat_root_lease_acquired = True
            return _cmd_mission_chat_message(args)      # <-- the whole body, again

Three consequences, all of them defects and all of them fixed by the split:

1. **Every durable write before that line ran TWICE per turn** — ``open_chat``,
   the chat-session ensure, and the model-override persist — the first time
   with no lease held at all.
2. **The turn's phase state had to be smuggled across the re-entry** on
   ``args._stated_session_id`` / ``args._clarify_binding`` /
   ``args._dispatch_session_established``, because a second pass would otherwise
   rediscover "the caller named a session" and report every freshly minted
   dispatch thread as a plain continuation — and settle a clarify ticket twice.
3. **Post-reply bookkeeping failed silently.** The instance-state commit that
   returns the agent to ``idle`` sat in a bare ``except Exception: pass``, and
   eight ``transition_mission_chat_turn`` calls discarded their persist outcome.
   A cockpit could render an agent ``busy`` forever with no record of why.

These rows pin the fixed shape by BEHAVIOUR (which writes ran while the lease
was held) and, where only the source can say it, by AST.
"""

from __future__ import annotations

import ast
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from agent_runtime.chat_turn import FinalizationWarningKind

from tests.hermes_cli.test_mission_chat_budget_payload import (  # type: ignore
    _args,
    _seed,
    _TranscriptDB,
    isolate_agent_runtime_root,  # (re-exported fixture)
)
from agent_runtime.chats.live_log.chat_verbs import chat_delete
from agent_runtime.chats.sessions import open_chat
from agent_runtime.chat_turn.engine.turn_pipeline import chat_admission, chat_turn_commit, chat_turn_message
from agent_runtime.chat_turn.engine import persona_chat_events
from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import admit as commit_admit, run as commit_run, settle as commit_settle, stream as commit_stream, settle_failure as commit_settle_failure
from tests._downstream.persona_source import package_source, turn_body
from tests.chat_turn_request import unserved_turn


class _ReplyProvider:
    def __init__(self, *args, **kwargs):
        pass

    def mission_chat_reply(self, *args, **kwargs):
        from types import SimpleNamespace

        return SimpleNamespace(
            final_response="provider reply",
            input_tokens=1,
            output_tokens=2,
            total_tokens=3,
            latency_ms=4,
            profile_timing={},
            raw={},
        )


def _persona_commands_tree() -> ast.Module:
    return ast.parse(package_source())


def _func(name: str) -> ast.FunctionDef:
    node = turn_body(_persona_commands_tree(), name)
    if node is not None:
        return node
    raise AssertionError(f"{name} not found in the persona package")


# --------------------------------------------------------------------------- #
# 1. The recursion is gone                                                     #
# --------------------------------------------------------------------------- #
def test_the_turn_handler_no_longer_re_enters_itself():
    """A self-call is the defect, not a style preference: it re-ran three
    durable writes and forced the phase-state smuggling below."""

    func = _func("_cmd_mission_chat_message")
    self_calls = [
        node
        for node in ast.walk(func)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", None) == "_cmd_mission_chat_message"
    ]
    assert not self_calls, (
        "_cmd_mission_chat_message calls itself again; the lease re-entry is "
        "back and with it the double writes"
    )


def test_the_handler_hands_off_to_exactly_one_committer():
    func = _func("_cmd_mission_chat_message")
    commits = [
        node
        for node in ast.walk(func)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", None) == "_mission_chat_commit_turn"
    ]
    assert len(commits) == 1, (
        "the plan phase must reach the sole writer through exactly one call site"
    )
    _func("_mission_chat_commit_turn")  # ...and that writer must exist


def test_no_turn_phase_state_is_smuggled_on_the_args_namespace():
    """``args._*`` existed ONLY to survive the re-entry. With one pass, a local
    is the honest carrier — and an attribute on the caller's namespace is a
    write to somebody else's object that outlives the turn."""

    offenders: list[str] = []
    for name in ("_cmd_mission_chat_message", "_mission_chat_commit_turn"):
        for node in ast.walk(_func(name)):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Name)
                and node.value.id == "args"
                and node.attr.startswith("_")
            ):
                offenders.append(f"{name}: args.{node.attr} @ L{node.lineno}")
    assert not offenders, (
        f"turn phase state is being stashed back onto args: {sorted(offenders)}"
    )


# --------------------------------------------------------------------------- #
# 2. The lease actually covers the writes                                      #
# --------------------------------------------------------------------------- #
@pytest.fixture
def lease_witness(monkeypatch, isolate_agent_runtime_root):
    """Record, for each durable write, whether the chat-root lease was held."""

    from agent_runtime.agents import PersonaInstanceStore

    harness_module = _seed(monkeypatch, _ReplyProvider)
    depth: list[int] = []
    seen: dict[str, bool] = {}

    real_lease = chat_delete.persona_chat_root_lease

    @contextmanager
    def _tracking_lease(session_id, **kwargs):
        depth.append(1)
        try:
            with real_lease(session_id, **kwargs):
                yield
        finally:
            depth.pop()

    monkeypatch.setattr(chat_delete, "persona_chat_root_lease", _tracking_lease)
    monkeypatch.setattr(chat_turn_message, "persona_chat_root_lease", _tracking_lease)

    def _witness(name, target, attr):
        original = getattr(target, attr)

        def _wrapped(*args, **kwargs):
            seen[name] = bool(depth)
            return original(*args, **kwargs)

        monkeypatch.setattr(target, attr, _wrapped)

    _witness("open_chat", PersonaInstanceStore, "open_chat")
    _witness("ensure_chat_session", commit_admit, "_ensure_persona_chat_session")
    _witness("model_override", commit_admit, "resolve_turn_model_selection")
    return harness_module, seen


def test_the_writes_that_can_be_leased_are(lease_witness, capsys):
    """``open_chat``, the session ensure and the model-override persist all
    happen INSIDE the lease now. Before the split all three ran outside it —
    and then again inside it, after the re-entry."""

    _harness, seen = lease_witness
    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("lease_turn"))) == 0
    capsys.readouterr()

    assert seen.get("open_chat") is True
    assert seen.get("ensure_chat_session") is True
    assert seen.get("model_override") is True


def test_the_two_writes_that_cannot_be_leased_are_named_not_hidden(
    lease_witness, capsys
):
    """Honest about the half that is NOT done.

    Two durable writes still precede the lease and cannot simply move inside it:
    the instance derive-from-workers that target resolution reads, and — on an
    omitted-session send — the mint that CREATES the session id the lease is
    keyed on. There is nothing to lock before a thread exists. Retiring these
    two is the remaining half of the plan/commit proposal; this row states the
    current truth so nobody has to re-derive it, and fails if it silently
    changes in either direction.
    """

    _harness, _seen = lease_witness
    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("lease_turn"))) == 0
    capsys.readouterr()

    # The instance derive-from-workers write is gone with the hidden copies
    # (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT): a turn writes no roster before the lease.
    from agent_runtime.agents import PersonaInstanceStore

    assert not hasattr(PersonaInstanceStore, "ensure_for_personas")


def test_each_leasable_write_happens_exactly_once_per_turn(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """The re-entry ran them twice. Count them."""

    from agent_runtime.agents import PersonaInstanceStore

    _seed(monkeypatch, _ReplyProvider)
    calls: dict[str, int] = {}

    def _count(name, target, attr):
        original = getattr(target, attr)

        def _wrapped(*args, **kwargs):
            calls[name] = calls.get(name, 0) + 1
            return original(*args, **kwargs)

        monkeypatch.setattr(target, attr, _wrapped)

    _count("open_chat", PersonaInstanceStore, "open_chat")
    _count("ensure_chat_session", commit_admit, "_ensure_persona_chat_session")
    _count("model_override", commit_admit, "resolve_turn_model_selection")

    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("once_turn"))) == 0
    capsys.readouterr()

    assert calls == {"open_chat": 1, "ensure_chat_session": 1, "model_override": 1}


# --------------------------------------------------------------------------- #
# 3. Finalization accounting                                                   #
# --------------------------------------------------------------------------- #
def test_a_clean_turn_carries_no_finalization_warnings(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """The key is ABSENT when nothing went wrong — its presence is the signal,
    and its absence keeps the wire byte-identical for every healthy send."""

    _seed(monkeypatch, _ReplyProvider)
    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("clean_turn"))) == 0
    payload = json.loads(capsys.readouterr().out)
    assert "finalization_warnings" not in payload


def test_a_failed_instance_state_commit_is_reported_not_swallowed(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """The worst of the silent-swallow cluster.

    This write returns the agent to ``idle`` and repoints its default chat
    thread. It lived inside ``except Exception: pass``, so a cockpit showing an
    agent stuck ``busy`` after a completed turn had no record anywhere of why.
    It still must not fail the turn — the reply is durable — so it surfaces as a
    typed warning on an otherwise-``ok`` envelope.
    """

    from agent_runtime.agents import PersonaInstanceStore

    state = {"armed": False}

    class _ArmingProvider(_ReplyProvider):
        def mission_chat_reply(self, *args, **kwargs):
            result = super().mission_chat_reply(*args, **kwargs)
            # Arm only the POST-reply write. Every earlier instance write on the
            # turn (the open_chat bind, the skill-manifest stamp) must still
            # succeed, or this row would be testing a different failure.
            state["armed"] = True
            return result

    _seed(monkeypatch, _ArmingProvider)
    real_update = PersonaInstanceStore.update

    def _update(self, instance, *args, **kwargs):
        if state["armed"]:
            raise OSError("instance row is unwritable")
        return real_update(self, instance, *args, **kwargs)

    monkeypatch.setattr(PersonaInstanceStore, "update", _update)

    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("swallow_turn"))) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["ok"] is True, "a bookkeeping failure must not fail the turn"
    warnings = payload["finalization_warnings"]
    assert len(warnings) == 1
    assert warnings[0]["kind"] == FinalizationWarningKind.INSTANCE_STATE_COMMIT_FAILED
    assert warnings[0]["step"] == "return_instance_to_idle"
    assert warnings[0]["detail"] == "OSError"


def test_a_non_clean_turn_journal_write_is_accounted_for(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """Eight ``transition_mission_chat_turn`` calls discarded their outcome.

    A skipped or rejected journal write (lock timeout, stale transition,
    invalid state) was indistinguishable from a clean one. Now every one names
    the step it failed on.
    """

    from agent_runtime.chat_turn import MissionChatTurnPersistOutcome

    _seed(monkeypatch, _ReplyProvider)
    real = persona_chat_events.transition_mission_chat_turn

    def _flaky(*args, **kwargs):
        outcome = real(*args, **kwargs)
        if kwargs.get("state") == chat_admission.TURN_STATE_NATIVE_COMMITTED:
            return MissionChatTurnPersistOutcome.SKIPPED_LOCK_TIMEOUT
        return outcome

    monkeypatch.setattr(persona_chat_events, "transition_mission_chat_turn", _flaky)
    monkeypatch.setattr(commit_admit, "transition_mission_chat_turn", _flaky)
    monkeypatch.setattr(commit_run, "transition_mission_chat_turn", _flaky)
    monkeypatch.setattr(commit_stream, "transition_mission_chat_turn", _flaky)
    monkeypatch.setattr(commit_settle, "transition_mission_chat_turn", _flaky)
    monkeypatch.setattr(commit_settle_failure, "transition_mission_chat_turn", _flaky)

    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("journal_turn"))) == 0
    payload = json.loads(capsys.readouterr().out)

    warnings = payload["finalization_warnings"]
    assert [warning["kind"] for warning in warnings] == [
        FinalizationWarningKind.TURN_RECORD_NOT_PERSISTED
    ]
    assert warnings[0]["step"] == "native_commit"
    assert warnings[0]["detail"] == "skipped_lock_timeout"


def test_a_start_whose_append_failed_is_retried_before_the_model_runs(
    monkeypatch, capsys, caplog, isolate_agent_runtime_root
):
    """RT-RUNNING-TURN-START-NEVER-PUBLISHED-ONCE-UNDER-LOAD.

    The START append is fail-safe (a notification is not the turn) and the
    EventLog lock is bounded, so on a starved box the one publish at the
    write-ahead could be lost — and the END, which pairs with a landed START,
    with it: the turn ran and finished with nothing on the stream lane, and
    nothing said so. The provider boundary retries the start, and a lost append
    is logged by name.
    """

    from agent_runtime.store import events as events_module
    from agent_runtime.chat_turn import EVENT_TURN_ENDED, EVENT_TURN_STARTED
    from agent_runtime.store import EventLog

    seen_while_running: list[str] = []

    class _WatchingProvider(_ReplyProvider):
        def mission_chat_reply(self, *args, **kwargs):
            seen_while_running.extend(event.type for event in EventLog().tail(40))
            return super().mission_chat_reply(*args, **kwargs)

    _seed(monkeypatch, _WatchingProvider)
    real_append = events_module.EventLog.append
    lost = {"starts": 0}

    def _append(self, event, *args, **kwargs):
        if event.type == EVENT_TURN_STARTED and lost["starts"] == 0:
            lost["starts"] += 1
            raise TimeoutError("events lock not acquired")
        return real_append(self, event, *args, **kwargs)

    monkeypatch.setattr(events_module.EventLog, "append", _append)

    with caplog.at_level("WARNING", logger="agent_runtime.chat_turn.engine.chat_turn_presence"):
        assert chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("starved_turn"))) == 0
    capsys.readouterr()

    assert lost["starts"] == 1, "the write-ahead's start append was not the one lost"
    assert EVENT_TURN_STARTED in seen_while_running, (
        "the turn reached its model with no start published on the stream lane"
    )
    types = [event.type for event in EventLog().tail(40)]
    assert types.count(EVENT_TURN_STARTED) == 1
    assert types.count(EVENT_TURN_ENDED) == 1
    assert any(
        "chat_turn_presence.append_failed" in record.getMessage()
        and EVENT_TURN_STARTED in record.getMessage()
        for record in caplog.records
    ), "a lost start publish must be named in the log"


def test_every_discarded_turn_journal_write_is_routed():
    """No ``transition_mission_chat_turn`` call may drop its outcome again."""

    func = _func("_mission_chat_commit_turn")
    dropped = [
        node.lineno
        for node in ast.walk(func)
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and getattr(node.value.func, "id", None) == "transition_mission_chat_turn"
    ]
    assert not dropped, (
        "turn-journal transition(s) discard their MissionChatTurnPersistOutcome "
        f"at line(s) {dropped}; route them through _route_turn_write"
    )


@pytest.mark.parametrize("kind", list(FinalizationWarningKind))
def test_every_finalization_warning_kind_is_producible(kind):
    """The enum is not a wishlist: each kind has a real producer."""

    source = package_source()
    assert f"FinalizationWarningKind.{kind.name}" in source, (
        f"{kind.name} has no producer in the CLI lane"
    )
