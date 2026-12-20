"""The first send reuses or places one instance, once (RT-PKG-THE-FIRST-SEND-REUSES-OR-PLACES-ONE-INSTANCE-ONCE).

Read at the consumer's door: ``perform_chat_turn`` with ``start`` (what ``runtime.chat.message`` calls),
``runtime.operator.conversation.status`` without a chat and ``runtime.persona.instance.open_chat``. The
witnesses are the instance store, the accept receipt and the spawn the worker would get.

Killing mutations (watched red, recorded in the landing commit):
- ``staff.idle_instances`` without ``start_claimed_instances`` -> two sends reuse one instance
  (``test_an_idle_instance_is_reused_once_and_a_room_seat_never``, ``test_competing_sends_across_processes_choose_once``);
- ``_perform_chat_turn`` replaying an ``allocating`` receipt -> a crashed start answers an empty replay
  (``test_a_crash_at_each_write_resumes_the_frozen_choice``);
- ``first_send_start._act`` re-choosing instead of following its chat's holder -> the moved root is undone
  (``test_a_resumed_start_follows_a_move_landed_since``);
- ``first_send_start._act`` keeping the receipt on a definitive refusal -> a retired pick leaves a receipt
  (``test_a_retire_between_choice_and_mint_refuses_and_leaves_nothing``);
- ``start_status`` without its owner check -> another account reads the start
  (``test_a_first_send_places_one_instance_and_its_retry_is_the_same_ack``);
- ``chat_open._move_target`` without the busy-holder arm -> the open stays on the busy holder
  (``test_open_chat_moves_a_same_agent_chat_on_its_own``);
- ``parse_start`` taking any target, or ``_start_admit`` passing a cached refused sign-in -> the start is accepted
  (``test_a_refused_start_creates_nothing``);
- ``move_chat`` skipping its own staffing fences -> the move does not wait for the start
  (``test_a_move_waits_for_a_start_holding_the_agents_fence``);
- the home arm without ``promote_on_send`` -> Home still offers the chat just sent into
  (``test_home_target_opens_homes_ready_chat``);
- the accept fingerprint without the start's tokens, or the access check without the start -> another
  workspace under one id is answered with this ack / the start is refused
  (``test_a_first_send_places_one_instance_and_its_retry_is_the_same_ack``).
"""

from __future__ import annotations

import multiprocessing
import os
import shutil
import threading

import pytest

from tests.serve_authority import minted

from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD, ChatTurnSpawnRefused, read_chat_turn_receipt
from agent_runtime.serve.rpc.serve_rpc.chat_send_params import perform_chat_turn_from_params
from agent_runtime.chat_turn.engine import first_send_start
from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.vocabulary import LOCAL_CONSOLE
from tests.agent_runtime.office_seed import seed_workspace_record
from tests.agent_runtime.test_serve_rpc_open_chat import PERSONA, WORKSPACE, qa_persona

SCOPE = "c" * 64
OTHER_SCOPE = "d" * 64


class _Crash(BaseException):
    """A process death at a write, in-process: it escapes every handler and every lock is let go."""


def _install_id() -> str:
    from agent_runtime.devices.gateway_identity import ensure_install_identity
    from agent_runtime.install_roots import roots

    return ensure_install_identity(roots.store_root()).install_id


def _params(turn: str, *, target: str = "new", **overrides) -> dict:
    start = {"install_id": _install_id(), "workspace_id": WORKSPACE, "target": target}
    return {"turn_request_id": turn, "persona_id": PERSONA, "message": "hello", "client_scope": SCOPE,
            "start": start, **overrides}


def _send(turn: str, spawned: list | None = None, **overrides):
    def spawn(_request_id, argv, key):
        if spawned is not None:
            spawned.append((key, argv))

    return perform_chat_turn_from_params(_params(turn, **overrides), verb=CHAT_MESSAGE_METHOD, spawn=spawn)


def _seats() -> set[str]:
    from agent_runtime.agents import PersonaInstanceStore

    return {i.id for i in PersonaInstanceStore().list_all() if i.persona_id == PERSONA and i.workspace_id == WORKSPACE}


def _seat(key: str) -> str:
    from agent_runtime.agents import perform_agent_place

    placed = perform_agent_place({"persona_id": PERSONA, "workspace_id": WORKSPACE, "idempotency_key": key,
                                  "client_scope": SCOPE}, authority=minted("runtime.agent.place"))
    assert placed.refusal is None, placed.refusal
    return placed.result["persona_instance_id"]


def _rpc(method: str, params: dict) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "s-1", "method": method, "params": params},
                                    context=RpcContext(caller=LOCAL_CONSOLE))


@pytest.fixture
def workspace(qa_persona):
    from agent_runtime.office import OfficeStore

    seed_workspace_record(WORKSPACE)
    OfficeStore().ensure_surface(WORKSPACE, created_by="seed")
    _install_id()


def test_a_first_send_places_one_instance_and_its_retry_is_the_same_ack(workspace):
    spawned: list = []
    first = _send("t-place", spawned)
    retry = _send("t-place", spawned)

    assert first.refusal is None, first.refusal
    start = first.result["start"]
    assert start["choice"] == "placed" and start["root"] == "adopted" and start["target"] == "new"
    assert _seats() == {start["persona_instance_id"]}
    assert first.result["queued"] is False and first.result["queue_position"] is None
    assert first.result["readiness"]["provider"] == "unknown"
    # The worker runs the chosen chat; it never mints or places.
    (_key, argv), = spawned
    assert argv[argv.index("--session-id") + 1] == start["session_id"]
    # A lost ack: the retry is the recorded ack, and nothing runs twice.
    assert retry.result["idempotent_replay"] is True
    assert retry.result["start"] == start and retry.result["request_id"] == first.result["request_id"]
    # The same id aimed at another workspace is another send: refused, never answered with this ack.
    elsewhere = _send("t-place", start={"install_id": _install_id(), "workspace_id": "ws_other", "target": "new"})
    assert elsewhere.refusal.data == {"reason": "turn_payload_conflict", "retry": "fix_first", "retryable": False}, elsewhere.refusal
    # Status before the client knows the chat, by its turn id alone; another account is refused.
    status = _rpc("runtime.operator.conversation.status", {"turn_request_id": "t-place", "client_scope": SCOPE})
    assert status["result"]["start"] == start and status["result"]["outcome"] == "unsettled", status
    foreign = _rpc("runtime.operator.conversation.status", {"turn_request_id": "t-place", "client_scope": OTHER_SCOPE})
    assert foreign["error"]["data"]["reason"] == "conversation_owner_changed", foreign


def test_an_idle_instance_is_reused_once_and_a_room_seat_never(workspace, monkeypatch):
    from agent_runtime.agents.create.agent_create import staff
    from agent_runtime.chat_turn import settle_chat_turn

    idle = _seat("seat-a")
    reused = _send("t-reuse").result["start"]
    claimed = _send("t-claimed").result["start"]

    assert (reused["choice"], reused["persona_instance_id"], reused["root"]) == ("reused", idle, "minted")
    # The first send's instance is claimed until its turn settles: the second never takes it.
    assert claimed["choice"] == "placed" and claimed["persona_instance_id"] != idle
    settle_chat_turn(turn_request_id="t-reuse", exit_code=0)
    settle_chat_turn(turn_request_id="t-claimed", exit_code=0)
    monkeypatch.setattr(staff, "running_group_chat_seats", lambda _install: frozenset({idle, claimed["persona_instance_id"]}))
    roomed = _send("t-room").result["start"]
    assert roomed["choice"] == "placed" and roomed["persona_instance_id"] not in {idle, claimed["persona_instance_id"]}


def test_restoring_a_frozen_start_cannot_spawn_it_again(workspace, monkeypatch, tmp_path):
    from agent_runtime.chat_turn import chat_turn_reservations_dir

    spawned = []
    folder = chat_turn_reservations_dir()
    backup = tmp_path / "frozen"

    def snapshot(step):
        if step == "W3":
            shutil.copytree(folder, backup)

    monkeypatch.setattr(first_send_start, "_after_write", snapshot)
    assert _send("t-restore", spawned).refusal is None
    shutil.rmtree(folder)
    shutil.copytree(backup, folder)
    refused = _send("t-restore", spawned)
    assert refused.refusal.data["reason"] == "chat_turn_continuity_lost"
    assert len(spawned) == 1


@pytest.mark.parametrize("crash_at", ["W1", "W2", "W3", "spawn"])
def test_a_crash_at_each_write_resumes_the_frozen_choice(workspace, monkeypatch, crash_at):
    spawned: list = []

    def crash(step):
        if step == crash_at:
            raise _Crash(step)

    monkeypatch.setattr(first_send_start, "_after_write", crash)
    if crash_at == "spawn":
        def refuse(*_args):
            raise ChatTurnSpawnRefused("draining", "draining")

        refused = perform_chat_turn_from_params(_params("t-crash"), verb=CHAT_MESSAGE_METHOD, spawn=refuse)
        assert refused.refusal.data["reason"] == "draining"
    else:
        with pytest.raises(_Crash):
            _send("t-crash", spawned)
    assert read_chat_turn_receipt("t-crash").state == "allocating"
    status = _rpc("runtime.operator.conversation.status", {"turn_request_id": "t-crash", "client_scope": SCOPE})
    assert status["result"]["outcome"] == "allocating", status
    monkeypatch.setattr(first_send_start, "_after_write", lambda _step: None)

    resumed = _send("t-crash", spawned)

    assert resumed.refusal is None and resumed.result["idempotent_replay"] is False, resumed
    assert _seats() == {resumed.result["start"]["persona_instance_id"]}, "one instance, whatever write it died at"
    assert len(spawned) == 1


def test_a_retire_between_choice_and_mint_refuses_and_leaves_nothing(workspace, monkeypatch):
    from agent_runtime.agents import perform_agent_retire

    idle = _seat("seat-a")

    def retire(step):
        if step == "W1":
            assert perform_agent_retire({"persona_instance_id": idle},
                                        authority=minted("runtime.agent.retire")).refusal is None

    monkeypatch.setattr(first_send_start, "_after_write", retire)
    refused = _send("t-retired")

    assert refused.refusal.data == {"reason": "instance_retired", "retry": "fix_first", "retryable": False}, refused.refusal
    assert read_chat_turn_receipt("t-retired") is None
    assert _seats() == set()


def test_a_resumed_start_follows_a_move_landed_since(workspace, monkeypatch):
    from agent_runtime.chats import move_chat
    from agent_runtime.chat_turn.engine.first_send_start import _start_chat_db

    first, second = _seat("seat-a"), _seat("seat-b")

    def crash(step):
        if step == "W3":
            raise _Crash(step)

    monkeypatch.setattr(first_send_start, "_after_write", crash)
    with pytest.raises(_Crash):
        _send("t-moved")
    frozen = read_chat_turn_receipt("t-moved").start
    other = second if frozen["persona_instance_id"] == first else first
    with _start_chat_db(session_id=frozen["session_id"]) as db:
        move_chat(session_db=db, session_id=frozen["session_id"], to_instance_id=other)
    monkeypatch.setattr(first_send_start, "_after_write", lambda _step: None)

    resumed = _send("t-moved").result["start"]

    assert resumed["session_id"] == frozen["session_id"] and resumed["persona_instance_id"] == other
    assert _seats() == {first, second}


@pytest.mark.parametrize(("change", "reason"), [
    ({"start": {"install_id": "inst_other", "workspace_id": WORKSPACE, "target": "new"}}, "installation_changed"),
    ({"workspace": "ws_nowhere"}, "workspace_not_found"),
    ({"start": {"install_id": "x", "workspace_id": WORKSPACE, "target": "elsewhere"}}, "start_invalid"),
    ({"session_id": "persona_chat_x"}, "start_with_session"),
    ({"auth": True}, "auth_failed"),
])
def test_a_refused_start_creates_nothing(workspace, monkeypatch, change, reason):
    from agent_runtime import agents
    from tests._downstream.split_package_source import patch_where_bound

    params = _params("t-refused")
    if change.pop("workspace", None):
        params["start"]["workspace_id"] = "ws_nowhere"
    if change.pop("auth", None):
        patch_where_bound(monkeypatch, agents, "cached_provider_readiness",
                          lambda _persona: {"provider": "not_ready", "reason": "auth_failed"})
    params.update(change)

    refused = perform_chat_turn_from_params(params, verb=CHAT_MESSAGE_METHOD, spawn=lambda *_: pytest.fail("never spawned"))

    assert refused.refusal.data["reason"] == reason, refused.refusal
    assert read_chat_turn_receipt("t-refused") is None and _seats() == set()


def _home(monkeypatch, holder: str) -> str:
    from agent_runtime.chat_turn import persona_chat_actor_prewarm
    from agent_runtime.chats import ensure_ready_chat

    monkeypatch.setattr(persona_chat_actor_prewarm, "request_chat_actor_prewarm", lambda root, **_: "queued")
    ready = ensure_ready_chat({"client_scope": SCOPE, "persona_id": PERSONA, "persona_instance_id": holder,
                               "install_id": _install_id()}, authority=minted("runtime.home.next_chat.ensure"))
    return ready["session_id"]


@pytest.mark.parametrize("holder_busy", [False, True])
def test_home_target_opens_homes_ready_chat(workspace, monkeypatch, holder_busy):
    from agent_runtime.agents.create.agent_create import staff
    from agent_runtime.chats import ready_chat

    holder = _seat("seat-home")
    ready = _home(monkeypatch, holder)
    if holder_busy:
        monkeypatch.setattr(staff, "running_group_chat_seats", lambda _install: frozenset({holder}))

    start = _send("t-home", target="home").result["start"]

    assert (start["choice"], start["root"], start["session_id"]) == ("home", "home", ready)
    assert (start["persona_instance_id"] == holder) is not holder_busy
    assert ready_chat({"client_scope": SCOPE}) == {"session_id": None}, "the send took it off Home"


#: A second presentation of one key while the first still holds its accept: typed, and retried with the same id.
_RETRY_SAME_ID = frozenset({"chat_admission_busy", "chat_turn_lock_unavailable"})


def _competing_send(turn: str, go, results) -> None:
    go.wait(30)
    spawned: list = []
    for _attempt in range(30):
        outcome = _send(turn, spawned)
        if outcome.refusal is None or outcome.refusal.data.get("reason") not in _RETRY_SAME_ID:
            break
    results.put((turn, outcome.result and outcome.result["start"], outcome.result and outcome.result["request_id"],
                 outcome.refusal and outcome.refusal.data, len(spawned)))


def _crashing_send(turn: str, results) -> None:
    first_send_start._after_write = lambda step: os._exit(137) if step == "W2" else None
    results.put(_send(turn).refusal)


def test_competing_sends_across_processes_choose_once(workspace):
    idle = _seat("seat-a")
    context = multiprocessing.get_context("spawn")
    go, results = context.Event(), context.Queue()
    turns = ["t-k1", "t-k1", "t-k2", "t-k3"]
    children = [context.Process(target=_competing_send, args=(turn, go, results)) for turn in turns]
    for child in children:
        child.start()
    go.set()
    answers = [results.get(timeout=180) for _ in children]
    for child in children:
        child.join(timeout=30)

    assert all(refusal is None for *_, refusal, _n in answers), answers
    assert sum(n for *_, n in answers) == 3, "one worker per turn id"
    same = [a for a in answers if a[0] == "t-k1"]
    assert same[0][1] == same[1][1] and same[0][2] == same[1][2], "one key, one choice"
    chosen = {turn: start["persona_instance_id"] for turn, start, *_ in answers}
    assert len(set(chosen.values())) == 3 and idle in chosen.values(), chosen
    assert _seats() == set(chosen.values())


def test_a_process_killed_mid_start_is_finished_by_its_retry(workspace):
    context = multiprocessing.get_context("spawn")
    results = context.Queue()
    child = context.Process(target=_crashing_send, args=("t-killed", results))
    child.start()
    child.join(timeout=180)
    assert child.exitcode == 137
    placed_by_the_dead = _seats()

    resumed = _send("t-killed").result["start"]

    assert _seats() == placed_by_the_dead == {resumed["persona_instance_id"]}


def test_open_chat_moves_a_same_agent_chat_on_its_own(workspace, monkeypatch):
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents.create.agent_create import staff

    first, second = _seat("seat-a"), _seat("seat-b")
    chat = PersonaInstanceStore().get(first).default_chat_session_id
    base = {"persona_id": PERSONA, "session_id": chat, "client_scope": SCOPE}

    named = _rpc("runtime.persona.instance.open_chat", {**base, "persona_instance_id": second})
    assert named["result"]["persona_instance_id"] == second, named
    assert named["result"]["moved_from_persona_instance_id"] == first
    # Its holder busy and no instance named: the open picks the idle one itself.
    monkeypatch.setattr(staff, "running_group_chat_seats", lambda _install: frozenset({second}))
    picked = _rpc("runtime.persona.instance.open_chat", base)
    assert picked["result"]["persona_instance_id"] == first, picked


def test_a_move_waits_for_a_start_holding_the_agents_fence(workspace, monkeypatch):
    first, second = _seat("seat-a"), _seat("seat-b")
    from agent_runtime.agents import PersonaInstanceStore

    chat = PersonaInstanceStore().get(second).default_chat_session_id
    chosen, release, order = threading.Event(), threading.Event(), []

    def hold(step):
        if step == "W1":
            chosen.set()
            release.wait(30)
            order.append("start")

    monkeypatch.setattr(first_send_start, "_after_write", hold)
    sender = threading.Thread(target=lambda: order.append(_send("t-fenced").result["start"]["persona_instance_id"]))
    sender.start()
    assert chosen.wait(60)
    mover = threading.Thread(target=lambda: order.append(_rpc("runtime.persona.instance.open_chat", {
        "persona_id": PERSONA, "session_id": chat, "persona_instance_id": first, "client_scope": SCOPE})))
    mover.start()
    mover.join(timeout=1.0)
    assert mover.is_alive(), "the move waits on the fence the start holds"
    release.set()
    sender.join(timeout=60)
    mover.join(timeout=60)

    assert order[0] == "start" and order[1] in {first, second}
    assert order[2]["result"]["persona_instance_id"] == first, order[2]
