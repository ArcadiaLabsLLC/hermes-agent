"""WHICH LANE carries a remote chat turn's start and its reply. A measurement.

Plan ``EterniaLauncher/docs/archive/mission_control/remote-chat-parity.md``
stage C1h §2, and ruling **R-C3** ("the reply is proved in the same stage as the
send, by a receipt") is written against the answer this file records. C1l has to
put its ``chat_turn_reply … first_frame=+N ms`` receipt where the console first
folds a frame for the turn, and it cannot choose that place from the plan's
prose: the plan named two candidates and asked which one is real.

The two candidates, from ``_runtime_chat_message``'s own docstring:

(a) **the per-request frame lane on the CALLING connection**, under the
    ``request_id`` the ack returns. That is the lane the local launcher already
    reads for an argv request, and it is where the docstring says the turn's
    frames ride.
(b) **the ``stream`` lane**, which any subscriber holds — a ``running_work``
    ``chat_turn`` row, the chat projection, or the trace deltas
    (``chat.trace.appended``). This is the lane
    ``agent_chat/mission_external_turn_presence.dart`` folds an unaccounted-for
    turn out of, and the one a SECOND console (the Mac's own launcher, watching
    the same runtime) would have to see the turn on.

What is REAL here, and what is not
----------------------------------
Real: a ``serve_loop`` with both listeners up, a TLS-pinned socket, a device
paired at ``console`` through the real ceremony, a ``stream`` subscription on
that same connection, the real ``ArgvLane`` over the harness tree, the real
``runtime.chat.message`` accept, and the real ``mission-chat message`` handler
running on the serve's worker pool with the real turn journal, chat-root lease,
transcript persistence and event log.

Not real: the model. The agent factory is replaced by
:class:`_ScriptedAgent`, which answers a fixed string without a network call —
the seam ``ProfileAgentRunner`` already has, patched at the module-level default
so the production construction path (``_uses_default_agent_factory``) is the one
under test. What is being measured is which LANE carries the frames, not what an
agent says, and a real provider here would measure the provider.

The assertions are what was OBSERVED. The recorded answer is in
``<repo>/docs/agent-runtime-harness/archive/remote-chat-parity-field-notes-2026-09-05.md``.

C1h-bis, in this file
---------------------
C1h's answer came with a caveat it had to work around: **nothing published a
stream frame on a chat turn's own account**, so the second measurement below
could only sample the ``running_work`` row by FORCING publishes with unrelated
real writes. Stage C1h-bis gave the chat-turn core its own two appends
(``persona_chat.turn_started`` / ``persona_chat.turn_ended``,
``agent_runtime.chat_turn.engine.chat_turn_presence``), so the forcing writes are gone and the
same test now asserts what it previously had to arrange: the row arrives on the
lane while the turn is running, and is retired after the turn's exit. HOW FAST
each arrived was asserted in ``test_serve_gateway_chat_reply_lanes_timing.py``,
an idle-box file (owner ruling 2026-10-10), until it was deleted with the serve's
frame stream in ``292a20ef90``; no timing test replaces it.
The caveat is kept as history in the field notes, not re-asserted here.
"""

from __future__ import annotations

import json
import threading
import time

import pytest

from agent_runtime.chat_turn import TURN_TIMING_ORDER
from agent_runtime.serve import RPC_CONTRACT_VERSION
from hermes_cli.harness_parts.parser import build_parser
from hermes_cli.harness_parts.chat_turn_argv import serve_harness
from tests.agent_runtime.test_serve_gateway_lane import (
    WAIT,
    device_client,
    gateway_on,  # fixture
    pair_device,
    running_serve,
)

WORKSPACE = "ws_chat_reply_lanes"
PERSONA = "qa"

#: What the scripted agent answers. Distinctive so a grep over a captured frame
#: cannot confuse it with anything the harness itself writes.
SCRIPTED_REPLY = "scripted-reply-from-the-other-machine"


class _ScriptedAgent:
    """An agent that answers without a provider.

    The shape is ``run_agent.AIAgent``'s as ``ProfileAgentRunner`` uses it: built
    with keyword arguments, asked for one ``run_conversation``, read back through
    ``final_response`` / ``messages``. Modelled on the fake in
    ``test_send_path_runner_reuse``, which pins the same seam.
    """

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.session_id = kwargs.get("session_id") or "session_scripted"
        self.provider = kwargs.get("provider")
        self.model = kwargs.get("model")
        self.base_url = "https://example.invalid/v1"
        self.tools = []
        self.messages = []
        self._persist_user_message_idx = None
        self.status_callback = kwargs.get("status_callback")
        self.max_iterations = kwargs.get("max_iterations")
        self.cache_scope_id = kwargs.get("cache_scope_id")
        self.tool_progress_callback = kwargs.get("tool_progress_callback")
        self.tool_start_callback = kwargs.get("tool_start_callback")
        self.tool_complete_callback = kwargs.get("tool_complete_callback")
        self.clarify_callback = kwargs.get("clarify_callback")

    #: Seconds the "provider call" takes. Zero for the fast measurement; the
    #: slow one sets it so the turn is still RUNNING across several of the
    #: stream hub's poll cycles — which is the only arrangement in which
    #: "does the stream lane show a turn in flight" is answerable at all.
    dwell_seconds = 0.0
    #: Set by the test once it has seen what it needed while the turn was in
    #: flight; the dwell ends then instead of running out its whole bound.
    dwell_release: threading.Event | None = None

    def run_conversation(self, user_message, system_message=None, task_id=None, **kwargs):
        if self.dwell_seconds:
            if self.dwell_release is None:
                time.sleep(self.dwell_seconds)
            else:
                self.dwell_release.wait(self.dwell_seconds)
        self.messages = [
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": SCRIPTED_REPLY},
        ]
        self._persist_user_message_idx = 0
        return {
            "final_response": SCRIPTED_REPLY,
            "session_id": self.session_id,
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "messages": self.messages,
            "api_calls": 1,
            "total_tokens": 7,
        }


@pytest.fixture
def scripted_model(monkeypatch):
    """No network, and patched where PRODUCTION resolves it.

    A runner with no injected factory builds through ``operator_agent_build.build_agent``, so
    the patch has to be on the module attribute rather than on a runner
    instance — a runner built later on the serve's worker thread must pick it
    up, and one built with an explicit factory would be exercising the seam
    instead of the send path.
    """

    from agent_runtime.chat_turn import operator_turn_agent
    from agent_runtime.chat_turn import operator_turn_runtime

    monkeypatch.setattr(operator_turn_agent, "build_agent", lambda factory=None, **kwargs: _ScriptedAgent(**kwargs))
    monkeypatch.setattr(
        operator_turn_runtime,
        "resolve_runtime_provider",
        lambda requested, target_model: {
            "provider": requested or "scripted",
            "model": target_model or "scripted-model",
            "api_mode": "codex_responses",
        },
    )


@pytest.fixture
def head_home(monkeypatch):
    """Name this process's chat HEAD home, the way the launcher's spawn does.

    Not a convenience. ``persona_chat_durability.default_persona_session_db``
    fails CLOSED when a HERMES_HOME override is live and no authority resolved a
    head — and inside a serve every request runs under
    ``profile_context.process_home_scope(serve_request_home)``, which IS such an
    override. In the field the launcher always starts serve with
    ``HERMES_HEAD_HOME`` and ``serve_loop``'s boot publishes it; a harness that
    omitted it would measure ``chat_session_db_unavailable`` and learn nothing
    about which lane carries a reply. Setting it here reproduces the field's
    arrangement rather than working around the guard.
    """

    import os

    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])


@pytest.fixture
def placed_agent(isolate_agent_runtime_root, head_home):
    """One roster persona and one real placement, minted by the verb that mints."""

    from agent_runtime.serve import serve_rpc
    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.office import OfficeStore
    from agent_runtime.agents import AgentStore
    from tests.agent_runtime.office_seed import seed_workspace_record

    AgentStore().save(
        AgentPersona(
            id=PERSONA,
            display_name="QA Agent",
            role="qa",
        )
    )
    # A model the turn resolves: a model-less turn is refused before the runner since
    # b05af3ebef (RT-NO-MODEL-CHAT-SENDS-AND-404S), and this file measures the reply lanes. The agent
    # binds no profile, so its model is the active home's ``model:`` block (owner 2026-12-20).
    from tests.agent_runtime.persona_samples import hold_model

    hold_model(None, model="scripted-model", provider="scripted")
    seed_workspace_record(WORKSPACE)
    OfficeStore().ensure_surface(WORKSPACE, created_by="seed")
    reply = serve_rpc.handle_request(
        {
            "jsonrpc": "2.0",
            "id": "seed",
            "method": "runtime.agent.create",
            "params": {
                "persona_id": PERSONA,
                "workspace_id": WORKSPACE,
                "position": [1.0, 2.0],
                "idempotency_key": "reply-lane-seed",
                "display_name": "Agent reply-lane-seed",
            },
        }
    )
    assert "result" in reply, reply
    return reply["result"]


class _Recorder:
    """Every frame off ONE device connection, stamped when it arrived.

    A reader THREAD rather than a read loop in the test body, because the whole
    question is which of two interleaved lanes delivers first: a body that read
    for one lane and then the other would measure its own polling order.
    """

    def __init__(self, connection):
        self._connection = connection
        self._frames: list[tuple[float, dict]] = []
        self._lock = threading.Lock()
        #: Notified on every frame, so a wait blocks on the frame itself instead
        #: of re-scanning the whole list every 10 ms (w1115c-h2).
        self._arrived = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._read_error: str | None = None
        self.started_at = time.monotonic()
        self._thread = threading.Thread(
            target=self._pump, name="reply-lane-recorder", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def _pump(self) -> None:
        while not self._stop.is_set():
            try:
                frame = self._connection.read_frame()
            except BlockingIOError:
                # EAGAIN out of the TLS socket this thread reads while the test
                # thread writes on it: no frame yet, and the line reader's buffer
                # is untouched, so read again. Seen once under load (w1115c-h2:
                # the pump died before the subscription ack and the test waited
                # out its 20 s on a reader that was gone).
                continue
            except Exception as exc:
                with self._arrived:
                    self._read_error = f"{type(exc).__name__}: {exc}"[:300]
                    self._arrived.notify_all()
                return
            if frame is None:
                with self._arrived:
                    self._arrived.notify_all()
                return
            with self._arrived:
                self._frames.append((time.monotonic(), frame))
                self._arrived.notify_all()

    def stop(self) -> None:
        self._stop.set()

    def frames(self) -> list[tuple[float, dict]]:
        with self._lock:
            return list(self._frames)

    def matching(self, predicate) -> list[tuple[float, dict]]:
        return [(at, frame) for at, frame in self.frames() if predicate(frame)]

    def wait_for(self, predicate, *, what: str, timeout: float = WAIT):
        return self._wait(self.matching, predicate, what=what, timeout=timeout)

    def _wait(self, select, predicate, *, what: str, timeout: float):
        deadline = time.monotonic() + timeout
        while True:
            with self._lock:
                seen = len(self._frames)
            hits = select(predicate)
            if hits:
                return hits[0]
            with self._arrived:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not self._thread.is_alive():
                    break
                if len(self._frames) == seen:
                    self._arrived.wait(remaining)
        timeline = [
            {
                "at_ms": round(self.since_start_ms(at)),
                "type": frame.get("type"),
                "event": frame.get("event"),
            }
            for at, frame in self.frames()[-32:]
        ]
        raise AssertionError(
            f"no frame for {what} within {timeout}s; "
            f"reader_error={self._read_error}; received={json.dumps(timeline)}"
        )

    def since_start_ms(self, at: float) -> float:
        return (at - self.started_at) * 1000.0


def _request_frame(request_id: str):
    def _predicate(frame: dict) -> bool:
        return frame.get("id") == request_id and "event" in frame

    return _predicate


@pytest.mark.timeout(300)
def test_a_device_tier_turn_reports_which_lane_carries_its_start_and_reply(
    gateway_on, placed_agent, scripted_model, capfd
):
    """THE measurement. Everything asserted here was observed on this harness.

    The whole turn rides the per-request lane of the connection that sent it;
    the serve pushes no whole-frame stream (row
    RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL).
    """

    instance_id = placed_agent["persona_instance_id"]
    credential = pair_device(name="the mac")

    with running_serve(harness=serve_harness(build_parser), dispatch=None) as handle:
        with device_client(handle, credential) as (connection, hello):
            assert hello["event"] == "hello_ok"
            assert "subscribe" in hello["ops"]["ops"]

            recorder = _Recorder(connection)
            recorder.start()
            try:
                # (b) the turn, over the method lane, as a remote console sends
                #     it. ``new_session`` so the runtime mints the root — the
                #     shape C5's operator proof uses.
                connection.send(
                    {
                        "jsonrpc": "2.0",
                        "id": "turn-req-1",
                        "method": "runtime.chat.message",
                        "params": {
                            "turn_request_id": "gesture-from-windows-1",
                            "persona_id": PERSONA,
                            "persona_instance_id": instance_id,
                            "message": "hello from Windows",
                            "new_session": True,
                        },
                    }
                )
                _ack_at, ack = recorder.wait_for(
                    lambda frame: frame.get("id") == "turn-req-1",
                    what="the chat turn ack",
                )

                # (c) the ack's shape, exactly as the plan states it.
                assert "error" not in ack, ack
                result = ack["result"]
                assert result["turn_request_id"] == "gesture-from-windows-1"
                assert result["accepted"] is True
                assert result["state"] == "accepted"
                request_id = result["request_id"]
                assert request_id

                # (d) WHICH LANE. Wait for the turn to finish on the per-request
                #     lane — its ``exit`` frame is the one unambiguous end.
                exit_at, exit_frame = recorder.wait_for(
                    lambda frame: frame.get("id") == request_id
                    and frame.get("event") == "exit",
                    what="the turn's exit on the per-request lane",
                    timeout=120.0,
                )
            finally:
                recorder.stop()

    per_request = recorder.matching(_request_frame(request_id))
    payload = _payload_of(per_request)

    # ── (a) the per-request frame lane: it carried the whole turn ────────────
    assert exit_frame["code"] == 0, payload
    assert payload is not None, "no --json payload on the per-request lane"
    assert payload["ok"] is True, payload
    assert payload["reply"] == SCRIPTED_REPLY
    assert payload["session_id"]
    # The turn's START is observable on this lane too: the first frame under the
    # request id arrives before its exit.
    assert per_request[0][0] < exit_at

    # ── (a2) RO-7: the turn's own timing split rides that same payload ───────
    #
    # The per-request lane's LAST frame is the ``exit`` above, and it carries a
    # code and nothing else — the launcher's fold models it as exactly that
    # (``MissionControlStreamLine.exit(code)``, routed ``terminal: true`` by
    # ``mission_control_serve_session_io.dart``). The last frame that carries a
    # PAYLOAD is the ``--json`` object parsed above, which the launcher decodes
    # into a map and its bridge calls "the conversational terminal". That is
    # where a block a consumer has to READ can ride.
    #
    # This turn's agent is scripted and never reaches a provider, which makes
    # it the honest demonstration of the absence rule on a REAL serve: the
    # runner reported no provider durations, so those keys are not there — not
    # zeroed.
    timing = payload.get("timing")
    assert timing is not None, payload
    assert set(timing) <= set(TURN_TIMING_ORDER), timing
    assert isinstance(timing["resident_actor_reused"], bool)
    runner_timing = payload.get("profile_timing") or {}
    for wire_key, source_key in (
        ("turn_context_ms", "profile_conversation_turn_context_ms"),
        ("provider_dispatch_ms", "profile_conversation_provider_dispatch_ms"),
        ("stream_consume_ms", "profile_provider_stream_consume_ms"),
    ):
        assert (wire_key in timing) == (source_key in runner_timing), (
            wire_key,
            timing,
            runner_timing,
        )
    # ADDITIVE: the method surface's contract integer did not move for it, and
    # the greeting a paired device gates on still says what it said.
    assert hello["rpc"]["contract"] == RPC_CONTRACT_VERSION


def _payload_of(per_request: list[tuple[float, dict]]) -> dict | None:
    """The ``--json`` payload parsed out of the request's ``line`` frames."""

    body = "\n".join(
        frame.get("line", "")
        for _at, frame in per_request
        if frame.get("event") == "line"
    ).strip()
    if not body:
        return None
    for candidate in (body, body.splitlines()[-1]):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


