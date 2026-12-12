"""The operator chat's turn runs on the gateway engine (row RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT).

Each test names the mutation that turns it red.
"""

import threading
import traceback

import pytest

from agent_runtime.chat_turn import (
    operator_gateway_door,
    operator_gateway_goal,
    operator_gateway_records,
    operator_gateway_session,
    operator_harness_notice,
)
from agent_runtime.chat_turn import AgentRunRequest, ProfileAgentRunner
from tests.agent_runtime.test_profile_runner import FakeAgent


class _StackAgent(FakeAgent):
    """Records the stack it converses on, and the message it was handed."""

    stacks: list = []
    messages: list = []

    def run_conversation(self, user_message, system_message=None, task_id=None):
        type(self).stacks.append("".join(traceback.format_stack()))
        type(self).messages.append(user_message)
        return super().run_conversation(user_message, system_message=system_message, task_id=task_id)


def _gateway_session(sid):
    from tui_gateway import server

    return server._sessions.get(sid)


def _run(message="hi", **kwargs):
    _StackAgent.stacks, _StackAgent.messages = [], []
    FakeAgent.response = None
    runner = ProfileAgentRunner(agent_factory=_StackAgent)
    kwargs.setdefault("root_chat_session_id", "root_operator_chat")
    kwargs.setdefault("session_id", kwargs["root_chat_session_id"])
    return runner.run(AgentRunRequest(profile=None, user_message=message, **kwargs))


def test_an_operator_turn_runs_inside_the_gateways_prompt_turn():
    # Red when ProfileAgentRunner._converse runs the turn's policy itself (``return turn.converse(agent)``
    # in place of ``operator_gateway_turn.run_turn``): the agent then converses off the gateway's turn.
    result = _run()

    assert result.final_response == "ok"
    assert len(_StackAgent.stacks) == 1
    assert "tui_gateway/prompt_turn.py" in _StackAgent.stacks[0].replace("\\", "/")  # a Windows stack spells paths with backslashes
    assert "in _invoke_agent" in _StackAgent.stacks[0]


def test_an_operator_chats_agent_is_built_once_by_the_engines_agent_build(monkeypatch):
    # Red when ``OperatorTurn.open_session`` builds the agent itself (``return self.construct_agent()``
    # in place of ``open_actor(self)``): a second builder beside the gateway's ``_make_agent``, and an
    # actor with no gateway session (the turn is then refused "the chat's gateway session is gone").
    stacks = []
    original = _StackAgent.__init__

    def recording_init(self, **kwargs):
        stacks.append("".join(traceback.format_stack()))
        original(self, **kwargs)

    monkeypatch.setattr(_StackAgent, "__init__", recording_init)

    result = _run(root_chat_session_id="root_built_once")

    assert result.final_response == "ok"
    assert len(stacks) == 1
    assert "tui_gateway/agent_factory.py" in stacks[0].replace("\\", "/") and "in _make_agent" in stacks[0]
    assert "operator_turn_policy.py" in stacks[0] and "in build_agent" in stacks[0]


def test_the_gateway_session_is_an_operator_session_with_the_message_from_the_operator_lane():
    # Red when run_turn submits the request's text (``"text": execution.request.user_message``): the
    # gateway then writes its own user row and hands its text in, and the door no longer takes the turn
    # (``_take`` admits only the empty submit), so the agent runs the bare text on no operator turn.
    _run("the composed message")

    assert _StackAgent.messages and "the composed message" in _StackAgent.messages[0]
    actors = list(operator_gateway_session._actors.values())
    assert actors
    session = _gateway_session(actors[-1].sid)
    assert session is not None and session.get("source") == operator_gateway_records.OPERATOR_SOURCE


def test_pin_session_holds_the_resolved_model_and_keeps_first_contact_out():
    # Red when pin_session stops writing ``model_override`` (the gateway's per-turn config sync would
    # switch the agent to the config model) or stops setting ``first_contact_owned``.
    agent = type("A", (), {"model": "m-operator", "provider": "p-operator"})()
    session = {"source": operator_gateway_records.OPERATOR_SOURCE, "agent": agent}

    operator_gateway_door.pin_session(session)

    assert session["model_override"] == {"model": "m-operator", "provider": "p-operator"}
    assert session["first_contact_owned"] is True

    other = {"source": "desktop", "agent": agent}
    operator_gateway_door.pin_session(other)
    assert "model_override" not in other and "first_contact_owned" not in other


def test_an_operator_turn_leaves_the_store_homes_config_alone(tmp_path):
    # Red when the gateway's first-contact note runs for an operator session (the
    # ``first_contact_owned`` skip in ``prompt_turn._stage_first_contact_onboarding_note`` removed): its
    # latch writes ``onboarding.seen.profile_build_offered`` into the store home's config.yaml.
    from hermes_constants import get_hermes_home

    config = get_hermes_home() / "config.yaml"
    before = config.read_text() if config.exists() else None

    _run()

    after = config.read_text() if config.exists() else None
    assert after == before


def test_the_gateways_own_goal_continuation_runs_nothing_on_an_operator_chat(monkeypatch):
    # Red when ``_is_goal_continuation`` is dropped from ``_gateway_turn``: the gateway's follow-up would
    # then be delivered as a second turn, and the goal would continue twice (the operator settle
    # continues it once, from the engine's decision).
    ran = []

    class Agent:
        session_id = "s1"

        def run_conversation(self, *args, **kwargs):
            ran.append(args)
            return {"final_response": "ran"}

    agent = Agent()
    peer = operator_gateway_records._StorePeer(None)
    operator_gateway_door._install_door(agent, "sid-1", peer)
    agent._operator_gateway_actor = operator_gateway_session._SessionActor("sid-1", "s1", peer, "root-1")
    monkeypatch.setattr(operator_gateway_door, "_is_goal_continuation", lambda actor, a, text: True)
    delivered = []
    monkeypatch.setattr(operator_gateway_door, "_deliver", lambda *a, **k: delivered.append(a) or {"x": 1})

    result = agent.run_conversation("[Continuing toward your standing goal]", conversation_history=[{"r": 1}])

    assert ran == [] and delivered == []
    assert result["interrupted"] is True and result["final_response"] == ""
    assert result["messages"] == [{"r": 1}]


def test_a_completion_the_gateway_claims_is_delivered_as_an_operator_turn(monkeypatch):
    # Red when ``_gateway_turn`` answers every gateway-started turn with an empty turn (the completion
    # the gateway's poller claimed for the chat is then lost: one drain, and it dropped it).
    class Agent:
        session_id = "s2"

        def run_conversation(self, *args, **kwargs):
            raise AssertionError("the gateway's own text never reaches the agent directly")

    agent = Agent()
    peer = operator_gateway_records._StorePeer(None)
    operator_gateway_door._install_door(agent, "sid-2", peer)
    agent._operator_gateway_actor = operator_gateway_session._SessionActor("sid-2", "s2", peer, "root-2")
    monkeypatch.setattr(operator_gateway_door, "_is_goal_continuation", lambda actor, a, text: False)
    delivered = []

    def deliver(a, actor, text, kwargs):
        delivered.append((actor.root, text))
        return {"final_response": "delivered"}

    monkeypatch.setattr(operator_gateway_door, "_deliver", deliver)

    result = agent.run_conversation("[background process finished]")

    assert delivered == [("root-2", "[background process finished]")]
    assert result == {"final_response": "delivered"}


def _judged_turn(before, after, monkeypatch):
    turn = operator_gateway_records._Turn(execution=None, text="")
    turn.agent = type("A", (), {"session_id": "tip"})()
    turn.goal_before = before
    turn.settled.set()
    monkeypatch.setitem(operator_gateway_goal._last_turn, "root-j", turn)
    monkeypatch.setattr(operator_gateway_goal, "_goal_mark", lambda home, key: after)

    class _Goal:
        state = None

    from agent_runtime.chat_turn import chat_goal

    monkeypatch.setattr(chat_goal, "manager", lambda root: _Goal())
    return operator_gateway_goal.EngineJudgedGoal("root-j").evaluate_after_turn("reply")


def test_the_settle_reads_the_engines_judgement_and_never_judges_again(monkeypatch):
    # Red when ``evaluate_after_turn`` stops comparing the goal before and after the turn
    # (``after[:2] == turn.goal_before[:2]`` dropped): an unjudged turn would then read the previous
    # turn's ``continue`` and continue the goal a second time.
    unjudged = _judged_turn((1, 10.0, "active", "continue", "r"), (1, 10.0, "active", "continue", "r"), monkeypatch)
    assert unjudged["should_continue"] is False and unjudged["verdict"] == "waiting"

    judged = _judged_turn((1, 10.0, "active", "continue", "r"), (2, 20.0, "active", "continue", "more"), monkeypatch)
    assert judged["should_continue"] is True and judged["reason"] == "more"

    done = _judged_turn((2, 20.0, "active", "continue", "r"), (3, 30.0, "done", "done", "finished"), monkeypatch)
    assert done["should_continue"] is False and done["status"] == "done"


def test_the_gateway_turn_waits_for_the_operator_settle_before_it_judges():
    # Red when the door stops waiting on ``turn.released`` (the gateway's judge then reads a turn the
    # operator lane has not settled, and a Work run's checking mark races it).
    class Agent:
        session_id = "s3"

        def run_conversation(self, *args, **kwargs):
            return {"final_response": "ok"}

    agent = Agent()
    peer = operator_gateway_records._StorePeer(None)
    operator_gateway_door._install_door(agent, "sid-3", peer)

    class _Execution:
        request = type("R", (), {"root_chat_session_id": None})()

        def converse(self, agent):
            return ({"final_response": "ok"}, agent, {})

    turn = operator_gateway_records._Turn(_Execution(), "")
    peer.pending["sid-3"] = __import__("collections").deque([turn])
    finished = threading.Event()
    threading.Thread(target=lambda: (agent.run_conversation(""), finished.set()), daemon=True).start()

    assert turn.done.wait(5)
    assert not finished.wait(0.3)
    turn.released.set()
    assert finished.wait(5)
    peer.settling.pop("sid-3", None)


def test_a_run_that_is_no_chat_is_refused_and_leaves_no_session_row():
    # Red when ``ProfileAgentRunner._converse`` runs a request with no chat root outside the engine again
    # (the second turn path the fold deleted: the agent then converses, here or on the engine), or mints
    # a session for it (a phantom row in the store).
    from hermes_constants import get_hermes_home
    from hermes_state import SessionDB

    from agent_runtime.chat_turn import ProfileRunnerError

    _StackAgent.stacks.clear()
    with pytest.raises(ProfileRunnerError, match="names no chat root"):
        _run(root_chat_session_id=None, session_id=None)

    assert _StackAgent.stacks == []
    db_path = get_hermes_home() / "state.db"
    if db_path.exists():
        db = SessionDB(db_path=db_path)
        try:
            assert db.session_count_ge(1) is False
        finally:
            db.close()


def test_the_gateways_factory_builds_only_operator_sessions_through_the_operator_lane(monkeypatch):
    # Red when ``worker_app_functions.operator_agent`` stops checking the session's source (every
    # gateway session, an Intelligence conversation's included, would then be built by the operator
    # lane, which refuses a build no operator turn asked for).
    from agent_runtime.conversations import worker_app_functions

    built = []
    monkeypatch.setattr(operator_gateway_door, "construct", lambda sid: built.append(sid) or "agent")

    assert worker_app_functions.operator_agent("sid-a", "desktop") is None
    assert worker_app_functions.operator_agent("sid-b", operator_gateway_records.OPERATOR_SOURCE) == "agent"
    assert built == ["sid-b"]


# ── the completion drain: the engine's poller for an open chat, this lane's wake for a closed one ──

from tests.agent_runtime.test_dispatch_delivery import SENDER_ROOT, resolvable_sender, store_home


def _completion():
    return {"type": "completion", "session_id": SENDER_ROOT, "session_key": SENDER_ROOT,
            "command": "sleep 1", "exit_code": 0, "output": "done"}


class _Forge:
    def __init__(self):
        self.calls = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return True, {"ok": True}


def _empty_queue():
    from terminal_backends.process_registry import process_registry

    while not process_registry.completion_queue.empty():
        process_registry.completion_queue.get_nowait()
    return process_registry


def test_a_completion_for_a_chat_with_an_open_engine_session_is_left_to_the_engine(store_home, resolvable_sender, monkeypatch):
    # Red when ``_chat_root_of_completion`` stops asking ``_engine_session_open`` (the lane would then
    # forge a second delivery of a completion the open session's own poller delivers).
    from copy import copy
    from queue import Queue

    from agent_runtime.dispatch_delivery import DrainPolicy
    from agent_runtime.dispatch_delivery.completions import BackgroundDrain
    from terminal_backends.process_registry import process_registry

    # Other sessions in this suite have live notification pollers on the global queue.
    registry = copy(process_registry)
    registry.completion_queue = Queue()
    actor = operator_gateway_session._SessionActor("sid-open", SENDER_ROOT, operator_gateway_records._StorePeer(None), SENDER_ROOT)
    monkeypatch.setitem(operator_gateway_session._actors, (actor.home, SENDER_ROOT), actor)
    registry.completion_queue.put(_completion())
    forge = _Forge()

    tally = BackgroundDrain(registry, forge, DrainPolicy(
        sender_persona=resolvable_sender, sender_is_idle=lambda root: True)).run()

    assert forge.calls == [] and tally["delivered"] == 0
    assert registry.completion_queue.get_nowait() == _completion()


def test_a_completion_parked_for_a_closed_chat_wakes_it_through_this_lane(store_home, resolvable_sender):
    # Red when ``BackgroundDrain.run`` stops claiming parked completions (``self._parked()``): the
    # engine's poller parks a completion whose chat has no open session, and nothing else opens it.
    from agent_runtime import dispatch_delivery
    from agent_runtime.dispatch_delivery import DrainPolicy
    from tui_gateway import notification_park

    _empty_queue()
    notification_park.clear()
    assert notification_park.park(_completion())
    forge = _Forge()

    tally = dispatch_delivery.drain_background_completions(
        policy=DrainPolicy(sender_persona=resolvable_sender, sender_is_idle=lambda root: True), forge=forge)

    assert tally["delivered"] == 1
    assert [call["root_session_id"] for call in forge.calls] == [SENDER_ROOT]
    assert notification_park.parked() == []


def test_importing_the_engine_in_process_leaves_the_serves_stdout_alone(monkeypatch):
    # Red when ``_import_gateway_keeping_stdout`` stops putting stdout back: the gateway's import swaps
    # ``sys.stdout`` for stderr (its stdio guard), and every reply line the serve prints afterwards
    # becomes a stderr frame the client never reads as the reply.
    import sys

    from agent_runtime.conversations import in_process_peer

    serve_stdout = object()
    monkeypatch.setattr(sys, "stdout", serve_stdout)
    monkeypatch.delitem(sys.modules, "tui_gateway.server", raising=False)
    imported = []

    def import_module(name):
        imported.append(name)
        sys.stdout = sys.stderr  # what tui_gateway/server.py does at import

    monkeypatch.setattr(in_process_peer, "_import_module", import_module)

    in_process_peer._import_gateway_keeping_stdout()

    assert imported == ["tui_gateway.server"]
    assert sys.stdout is serve_stdout


def test_the_gateway_is_imported_under_the_process_home_not_the_turns_profile(monkeypatch, tmp_path):
    # The gateway captures its launch home at import (``server._hermes_home``). On a phone the first
    # import is an agent's first chat turn, scoped to its own profile; captured there, the gateway read
    # that profile as the launch one and refused every resume "session not found" (the owner's phone,
    # RT-FU-A-PHONE-AGENT-WITH-ITS-OWN-PROFILE-SENDS-WITHOUT-PYDANTIC). Positive control: the turn's own
    # scope reads the agent's home. Red when the import runs without the process-home scope.
    import sys

    from hermes_constants import get_hermes_home, reset_hermes_home_override, set_hermes_home_override

    from agent_runtime.conversations import in_process_peer

    root, agent_home = tmp_path / "root", tmp_path / "root" / "profiles" / "neko"
    agent_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(root))
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.delitem(sys.modules, "tui_gateway.server", raising=False)
    seen = []
    monkeypatch.setattr(in_process_peer, "_import_module", lambda name: seen.append(get_hermes_home()))

    token = set_hermes_home_override(agent_home)  # the agent's turn
    try:
        assert get_hermes_home() == agent_home
        in_process_peer._import_gateway_keeping_stdout()
        assert get_hermes_home() == agent_home  # the turn's own scope is put back
    finally:
        reset_hermes_home_override(token)

    assert seen == [root]


# ── a second profile's turn on the engine reads its own secrets (RT-FU-A-HELPERS-FIXTURE-TURN-…) ──


def _secret_probe(monkeypatch):
    """Record what ``get_secret`` answers inside the run's scopes, wherever the run is."""
    from agent.secret_scope import get_secret
    from agent_runtime.chat_turn import operator_turn_policy

    reads = []

    def probe(request):
        try:
            reads.append((request.profile, get_secret("SW75_PROBE_SECRET")))
        except Exception as exc:  # UnscopedSecretError: the run had no scope while the serve multiplexed
            reads.append((request.profile, type(exc).__name__))

    monkeypatch.setattr(operator_turn_policy, "refuse_an_unusable_chosen_credential", probe)
    return reads


def test_a_second_profiles_helper_turn_and_a_queued_follow_up_run_under_their_own_secrets(monkeypatch):
    # The helper's chat lives in its own profile's store, so the engine opens a gateway session on that
    # profile and the whole serve starts multiplexing (fail-closed ``get_secret``). Seen live: every
    # later operator turn was refused "provider unavailable" with UnscopedSecretError.
    # Red when ``persona_profile_context`` stops entering ``profile_secret_fallback`` (the reads raise
    # UnscopedSecretError), and red when the fallback binds the launch profile for every run
    # (``home = get_process_hermes_home()``: the helper's second turn then reads the launch profile's
    # secret while its actor is acquired).
    from agent.secret_scope import is_multiplex_active, set_multiplex_active
    from hermes_cli.profiles import get_profile_dir
    from hermes_constants import get_hermes_home
    from hermes_state import SessionDB
    from tui_gateway import launch_profile_policy, server

    (get_hermes_home() / ".env").write_text("SW75_PROBE_SECRET=launch-value\n", encoding="utf-8")
    helper_home = get_profile_dir("sw75helper")
    helper_home.mkdir(parents=True)
    (helper_home / "config.yaml").write_text("model:\n  default: m\n", encoding="utf-8")
    (helper_home / ".env").write_text("SW75_PROBE_SECRET=helper-value\n", encoding="utf-8")
    reads = _secret_probe(monkeypatch)
    helper_db = SessionDB(db_path=helper_home / "state.db")
    assert not is_multiplex_active()
    try:
        FakeAgent.response = None
        helper = ProfileAgentRunner(agent_factory=_StackAgent, session_db=helper_db).run(AgentRunRequest(
            profile="sw75helper", user_message="helper", root_chat_session_id="root_helper_chat",
            session_id="root_helper_chat"))
        assert helper.final_response == "ok"
        assert is_multiplex_active(), "the helper's gateway session made the serve multiplex"
        # The helper's next turn: its actor is acquired on this (serve) thread, outside the engine's
        # own turn scope, so the run's fallback is what answers there.
        again = ProfileAgentRunner(agent_factory=_StackAgent, session_db=helper_db).run(AgentRunRequest(
            profile="sw75helper", user_message="helper again", root_chat_session_id="root_helper_chat_2",
            session_id="root_helper_chat_2"))
        assert again.final_response == "ok"
        follow_up = _run("the queued follow-up", root_chat_session_id="root_lead_chat")
        assert follow_up.final_response == "ok"
    finally:
        set_multiplex_active(False)
        launch_profile_policy._snapshot = None
        server._served_profile_homes.discard(helper_home)
        helper_db.close()

    assert reads, "the probe ran"
    assert ("sw75helper", "helper-value") in reads, reads
    assert (None, "launch-value") in reads, reads
    assert not [value for _profile, value in reads if value == "UnscopedSecretError"], reads
    assert ("sw75helper", "launch-value") not in reads, reads


# ── an agent whose transport this build lacks (RT-FU-A-PHONE-BUNDLE-SHIPS-EVERY-PROVIDER-TRANSPORT) ──


def test_an_agent_whose_transport_this_build_lacks_is_refused_before_a_token(monkeypatch):
    # On the owner's phone the bundle had no anthropic transport: every Claude turn died later on
    # ``None.build_kwargs``, retried three times as an unknown failure. Refused here, typed, the console
    # reads ``runtime_dependency_missing``. Positive controls: a shipped transport and a mode no in-tree
    # transport builds both pass.
    from types import SimpleNamespace

    from agent import transports
    import pytest

    from agent_runtime.chat_turn import refuse_an_unshipped_transport
    from agent_runtime.providers.dependency_error import ProviderDependencyError

    claude = SimpleNamespace(api_mode="anthropic_messages", provider="anthropic", model="claude-opus-5-5")
    monkeypatch.setattr(transports, "get_transport", lambda mode: None)
    with pytest.raises(ProviderDependencyError) as refused:
        refuse_an_unshipped_transport(claude)
    assert refused.value.reason == "runtime_dependency_missing"
    assert refused.value.provider == "anthropic" and refused.value.model == "claude-opus-5-5"
    assert "anthropic_messages" in refused.value.repair_hint

    refuse_an_unshipped_transport(SimpleNamespace(api_mode="codex_app_server", provider="openai-codex"))
    monkeypatch.setattr(transports, "get_transport", lambda mode: object())
    refuse_an_unshipped_transport(claude)


# ── a harness notice ends with its turn (RT-FU-A-TOOL-AVAILABILITY-NOTICE-RE-SENDS-ITSELF-AS-A-NEW-CHAT-TURN-EVERY-FEW-SECONDS) ──
#
# On 2026-11-23 the owner's serve ran 85 turns of one "launcher_qa unavailable" notice into Neko's chat:
# the turn steered the notice, called no tool, the finalizer handed it back as ``pending_steer``, the
# gateway requeued it as the chat's next prompt, and the door delivered that prompt as a new turn,
# which steered the notice again.

_NOTICE = ("[harness] MCP tools: launcher_qa (mcp_not_registered_on_lane) — declared for this persona but NOT "
           "available on this turn, so no mcp__<server>__* tools for it are in your tool list.")


def _notice_steer(*extra_user_steer):
    from agent_runtime.upstream_doors import PendingSteer, join_pending_steer
    from agent_runtime.persona_chat_history.vocabulary import RUNTIME_NOTICE_TOOL_AVAILABILITY, runtime_notice

    steer = PendingSteer.from_text(runtime_notice(_NOTICE, title="Tool availability update",
                                                  code=RUNTIME_NOTICE_TOOL_AVAILABILITY))
    for text in extra_user_steer:
        steer = join_pending_steer(steer, text)
    return steer


@pytest.fixture
def _fresh_repeats():
    operator_harness_notice._recent_deliveries.clear()
    yield
    operator_harness_notice._recent_deliveries.clear()


def _operator_door(monkeypatch, sid, root, result_of_turn):
    """An agent with the door installed whose delivered turns each end with ``result_of_turn()``."""

    class Agent:
        session_id = f"s-{sid}"

        def run_conversation(self, *args, **kwargs):
            raise AssertionError("a gateway turn's own text never reaches the agent directly")

    agent = Agent()
    peer = operator_gateway_records._StorePeer(None)
    operator_gateway_door._install_door(agent, sid, peer)
    agent._operator_gateway_actor = operator_gateway_session._SessionActor(sid, agent.session_id, peer, root)
    monkeypatch.setattr(operator_gateway_door, "_is_goal_continuation", lambda actor, a, text: False)
    from agent_runtime.dispatch_delivery import forge

    delivered = []

    def forge_delivery_turn(**kwargs):
        delivered.append(kwargs["message"])
        operator_gateway_door._inline_turn.get().outcome = (result_of_turn(), agent, {})
        return True, {"ok": True}

    monkeypatch.setattr(forge, "_sender_persona", lambda root_id: ("neko", "inst-1"))
    monkeypatch.setattr(forge, "forge_delivery_turn", forge_delivery_turn)
    return agent, delivered


def test_a_notice_left_over_at_a_turns_end_is_never_requeued_as_the_chats_next_prompt(monkeypatch):
    # Red when ``drop_harness_steer`` returns ``result`` untouched (the operator turn then hands the
    # gateway its notice as ``pending_steer``, which the gateway requeues as the chat's next prompt).
    # What a person steered in the same turn is kept.
    class Agent:
        session_id = "s-n1"

        def run_conversation(self, *args, **kwargs):
            raise AssertionError("unused")

    agent = Agent()
    peer = operator_gateway_records._StorePeer(None)
    operator_gateway_door._install_door(agent, "sid-n1", peer)

    class _Execution:
        request = type("R", (), {"root_chat_session_id": None})()

        def __init__(self, steer):
            self.steer = steer

        def converse(self, agent):
            return ({"final_response": "ok", "pending_steer": self.steer}, agent, {})

    for steer, expected in ((_notice_steer(), None), (_notice_steer("also check the build"), "also check the build"),
                            (str(_NOTICE), None)):
        turn = operator_gateway_records._Turn(_Execution(steer), "")
        peer.pending["sid-n1"] = __import__("collections").deque([turn])
        turn.released.set()
        result = agent.run_conversation("")
        peer.settling.pop("sid-n1", None)
        assert result.get("pending_steer") == expected, (steer, result)


def test_a_gateway_turn_carrying_a_harness_notice_is_never_delivered(monkeypatch, _fresh_repeats):
    # Red when ``_gateway_turn`` stops asking ``is_harness_notice`` (a requeued notice is then forged as
    # a new delivery turn of the chat). A completion the gateway claimed is still delivered.
    agent, delivered = _operator_door(monkeypatch, "sid-n2", "root-n2", lambda: {"final_response": "ok"})

    for text in (_NOTICE, "- " + _NOTICE,
                 "[Runtime note: background event, not a user instruction]\n" + _NOTICE):
        result = agent.run_conversation(text)
        assert result["interrupted"] is True and result["final_response"] == ""
    assert delivered == []
    assert agent.run_conversation("[background process finished]") == {"final_response": "ok"}
    assert delivered == ["[background process finished]"]


def test_the_same_delivery_to_a_chat_stops_at_the_repeat_limit(monkeypatch, _fresh_repeats):
    # Red when ``_repeat_refused`` answers False (one message re-sent to a chat then bills a model each
    # time, without end). Another chat, and another message, are counted apart.
    agent, delivered = _operator_door(monkeypatch, "sid-n3", "root-n3", lambda: {"final_response": "ok"})

    results = [agent.run_conversation("[background process finished]") for _ in range(6)]

    assert len(delivered) == operator_harness_notice._REPEAT_LIMIT
    assert results[-1]["interrupted"] is True and results[-1]["final_response"] == ""
    assert agent.run_conversation("[another process finished]") == {"final_response": "ok"}
    other, _ = _operator_door(monkeypatch, "sid-n4", "root-n4", lambda: {"final_response": "ok"})
    assert other.run_conversation("[background process finished]") == {"final_response": "ok"}


def test_a_turn_whose_admission_notice_is_raised_produces_at_most_one_delivery(monkeypatch, _fresh_repeats):
    # The 2026-11-23 loop, end to end on the door: every delivered turn raises the notice and calls no
    # tool, and the gateway submits whatever ``pending_steer`` a turn hands back (as
    # ``tui_gateway.prompt_turn._run_post_turn_followups`` does). One completion makes one delivery.
    # Red when ``drop_harness_steer`` returns ``result`` untouched (the notice is submitted again, 2
    # submits); with the ``is_harness_notice`` guard in ``_gateway_turn`` also removed, the loop runs
    # until the repeat limit stops it (3 deliveries, not 1).
    agent, delivered = _operator_door(
        monkeypatch, "sid-n5", "root-n5", lambda: {"final_response": "tools unavailable", "pending_steer": _notice_steer()})

    prompt, submits = "[background process finished]", 0
    while prompt and submits < 10:
        submits += 1
        result = agent.run_conversation(prompt)
        steer = result.get("pending_steer") if isinstance(result, dict) else None
        prompt = str(steer) if steer else None

    assert delivered == ["[background process finished]"]
    assert submits == 1
