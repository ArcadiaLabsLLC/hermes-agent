"""A paired device of another account cannot act on a chat through its side doors.

Rows ``RT-PKG-QUEUEING-A-SKILL-INTO-A-CHAT-CHECKS-WHICH-ACCOUNT-OWNS-IT``,
``RT-PKG-AN-AGENTS-TRACE-GOAL-AND-FILE-READS-CHECK-WHICH-ACCOUNT-ASKS`` (the goal verbs) and
``RT-PKG-A-COMPRESSED-CHATS-CONTINUATION-CARRIES-ITS-ACCOUNT``. Driven through
``serve_rpc.handle_request`` as a paired device: the dispatcher hands the device's checked account
down and each door takes the one owner rule (``persona_chat_history.messages.chat_owner_refusal``).
The device's own account and untagged chats pass; another account's is refused 4090
``conversation_owner_changed``.
"""

from __future__ import annotations
from agent_runtime import rpc_methods  # noqa: E402

import os
from contextlib import closing
from unittest.mock import patch

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.serve.rpc.serve_rpc import caller_scope
from agent_runtime.serve import ERR_CONFLICT, RpcContext
from agent_runtime.upstream_doors import session_store
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, RpcCaller
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.test_operator_conversation_attachment import fixture

ACCOUNT_A, ACCOUNT_B = "a" * 64, "b" * 64
GOAL_VERBS = ("set", "status", "pause", "resume", "clear")


def _spawn(reply) -> bool:
    _spawn.last = reply()
    return True


def _device(monkeypatch, bound: str) -> RpcContext:
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("phone", bound))
    return RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="console"),
                      spawn_reply=_spawn)


def _console() -> RpcContext:
    return RpcContext(caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key="c", transport="socket"),
                      spawn_reply=_spawn)


def _call(method: str, params: dict, context: RpcContext) -> dict:
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)
    return _spawn.last if reply == {"deferred": True} else reply


def _chat(tmp_path, monkeypatch, owner: str | None, *, episode: bool = False) -> dict:
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    metadata = {"client_scope": owner} if owner is not None else {}
    if episode:
        metadata["lens_monitor_id"] = "status"
    if metadata:
        with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
            session_store(db).sessions.patch_model_config(target["session_id"], metadata)
    return target


def _refused(reply: dict) -> bool:
    error = reply.get("error") or {}
    return error.get("code") == ERR_CONFLICT and error.get("data", {}).get("reason") == "conversation_owner_changed"


# ── queueing a skill ─────────────────────────────────────────────────────


@pytest.fixture
def queued(monkeypatch) -> list:
    from agent_runtime import skills
    from agent_runtime.chats import queue_skill

    seen: list = []
    monkeypatch.setattr(queue_skill, "rejected_chat_skills", lambda names: {})
    monkeypatch.setattr(skills, "queue_skills_for_next_turn", lambda **kw: seen.append(kw) or {"skills": kw["skills"]})
    return seen


def _queue(target: dict) -> dict:
    return {"persona_id": "builder", "session_id": target["session_id"], "skill": "review"}


def test_a_device_of_another_account_cannot_queue_a_skill_onto_the_chat(tmp_path, monkeypatch, queued):
    """Kill-mutations: skip ``chat_owner_refusal`` in ``queue_skills_next_turn``, or drop ``client_scope``
    from the method's published params (the dispatcher's scope never reaches the door) -> account B
    queues, red."""
    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    assert _refused(_call("runtime.chat.queue_skill", _queue(target), _device(monkeypatch, ACCOUNT_B)))
    assert queued == []


@pytest.mark.parametrize("owner", [ACCOUNT_A, None], ids=["own", "untagged"])
def test_a_device_queues_onto_its_own_accounts_chat_and_an_untagged_one(tmp_path, monkeypatch, queued, owner):
    """Kill-mutation: refuse every scoped call in ``chat_owner_refusal`` -> red."""
    target = _chat(tmp_path, monkeypatch, owner)
    reply = _call("runtime.chat.queue_skill", _queue(target), _device(monkeypatch, ACCOUNT_A))
    assert reply["result"]["queued_skills"] == ["review"], reply
    assert [entry["session_id"] for entry in queued] == [target["session_id"]]


# ── the goal verbs ───────────────────────────────────────────────────────


def _goal(verb: str, target: dict, context: RpcContext, **extra) -> dict:
    return _call(f"runtime.chat.goal.{verb}", {"session_id": target["session_id"], **extra}, context)


@pytest.mark.parametrize("verb", GOAL_VERBS)
def test_a_device_of_another_account_cannot_drive_the_chats_goal(tmp_path, monkeypatch, verb):
    """Kill-mutation: skip the owner check in ``rpc_methods.chat_goal._goal_reply`` -> account B
    sets, reads, pauses or clears A's goal, red."""
    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    assert _goal("set", target, _console(), goal="A's goal")["result"]["goal"]["status"] == "active"
    extra = {"goal": "B's goal"} if verb == "set" else {}
    assert _refused(_goal(verb, target, _device(monkeypatch, ACCOUNT_B), **extra))
    after = _goal("status", target, _console())["result"]["goal"]
    assert (after["status"], after["goal"]) == ("active", "A's goal")


@pytest.mark.parametrize("owner", [ACCOUNT_A, None], ids=["own", "untagged"])
def test_a_device_drives_its_own_accounts_chats_goal_and_an_untagged_ones(tmp_path, monkeypatch, owner):
    """Kill-mutation: refuse every scoped call in ``chat_owner_refusal`` -> red."""
    target = _chat(tmp_path, monkeypatch, owner)
    device = _device(monkeypatch, ACCOUNT_A)
    assert _goal("set", target, device, goal="ship it")["result"]["goal"]["status"] == "active"
    assert _goal("pause", target, device)["result"]["goal"]["status"] == "paused"


# ── a compressed chat's continuation ─────────────────────────────────────


def _compress(home, session_id: str) -> str:
    from unittest.mock import MagicMock

    from tests.gateway.fixtures.storage_handles import storage_handle

    with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key"}):
        from run_agent import AIAgent

        agent = AIAgent(api_key="test-key", base_url="https://openrouter.ai/api/v1", model="test/model",
                        platform="cli", quiet_mode=True, persistence=storage_handle(home), session_id=session_id,
                        skip_context_files=True, skip_memory=True)
    compressor = MagicMock()
    compressor.compress.return_value = [{"role": "user", "content": "[CONTEXT COMPACTION] summary"},
                                        {"role": "user", "content": "tail"}]
    compressor.compression_count = 1
    compressor.last_prompt_tokens = compressor.last_completion_tokens = 0
    compressor._last_summary_error = compressor._last_aux_model_failure_model = None
    compressor._last_aux_model_failure_error = None
    compressor._last_compress_aborted = compressor._last_summary_auth_failure = False
    agent.context_compressor = compressor
    agent.compression_in_place = False
    agent._persona_chat_root_session_id = session_id
    agent._compress_context([{"role": "user", "content": f"m{i}"} for i in range(20)], "sys",
                            approx_tokens=120_000)
    assert agent.session_id != session_id, "the compression did not rotate"
    return agent.session_id


def test_a_compressed_chats_continuation_is_refused_to_another_account(tmp_path, monkeypatch):
    """Kill-mutation: drop ``client_scope`` from ``compression_metadata.CHILD_INHERITED_KEYS`` -> the
    child reads as untagged and account B reads it, red."""
    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    child = _compress(tmp_path / "home", target["session_id"])
    assert _refused(_call("runtime.persona.chat.history", {"session_id": child}, _device(monkeypatch, ACCOUNT_B)))
    assert "result" in _call("runtime.persona.chat.history", {"session_id": child}, _device(monkeypatch, ACCOUNT_A))


def test_an_operator_only_episode_stays_private_after_compression(tmp_path, monkeypatch):
    target = _chat(tmp_path, monkeypatch, None, episode=True)
    child = _compress(tmp_path / "home", target["session_id"])
    params = {"session_id": child}
    assert "result" in _call("runtime.persona.chat.history", params, _console())
    assert _refused(_call("runtime.persona.chat.history", params, _device(monkeypatch, ACCOUNT_B)))


# ── a remembered chat's presence ─────────────────────────────────────────


def test_a_remembered_chats_presence_is_its_own_read(tmp_path, monkeypatch):
    """Row ``RT-PKG-AN-AGENTS-CHAT-LIST-SAYS-WHO-OWNS-EACH-CHAT-AND-WHETHER-ITS-SESSION-IS-STILL-THERE``:
    whether a chat Eternia remembers is still stored is that chat's ``runtime.operator.conversation.read``,
    which answers ``session_not_found`` once its session is deleted (``runtime.persona.chat.history``
    answers an empty page instead, so it cannot tell). Kill-mutation: drop the ``row is None`` refusal in
    ``persona_chat_history.messages.existing_chat_session`` -> the deleted chat reads present, red."""
    target = _chat(tmp_path, monkeypatch, None)
    params = {k: target[k] for k in ("install_id", "workspace_id", "persona_id", "persona_instance_id", "session_id")}
    assert "result" in _call("runtime.operator.conversation.read", params, _console())
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        assert db.sessions.delete(target['session_id'], media_root=str(db.scope.profile_dir / 'media'))
    error = _call("runtime.operator.conversation.read", params, _console())["error"]
    assert error["data"]["reason"] == "session_not_found", error


# ── a chat's pictures by handle ──────────────────────────────────────────


@pytest.fixture
def pictured(tmp_path, monkeypatch):
    """A's chat declares one picture in its live-log mirror (the file named for the chat's session)."""
    import json

    from agent_runtime.chats import chat_live_log
    from agent_runtime.chat_media import digests

    def seed(owner: str | None, *, episode: bool = False) -> str:
        target = _chat(tmp_path, monkeypatch, owner, episode=episode)
        chat_live_log.reset_chat_live_log_state()
        digests.MEMO.clear()
        chat_live_log.capture_chat_live_log_root(head_home=tmp_path / "home")
        shot = tmp_path / "shots" / "proof.png"
        shot.parent.mkdir(parents=True)
        shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"proof" * 40)
        logs = tmp_path / "home" / chat_live_log.CHAT_LIVE_LOG_DIRNAME
        logs.mkdir(parents=True, exist_ok=True)
        (logs / f"{target['session_id']}.jsonl").write_text(json.dumps(
            {"ts": "2026-12-12T00:00:00Z", "kind": "message", "role": "agent", "text": f"MEDIA:{shot}"}) + "\n",
            encoding="utf-8")
        return str(shot)

    yield seed
    chat_live_log.reset_chat_live_log_state()
    digests.MEMO.clear()


def _pictures(context: RpcContext) -> dict[str, str]:
    rows = _call("runtime.media.index", {}, context)["result"]["artifacts"]
    return {row["reference"]: row["handle"] for row in rows if row["kind"] == "image"}


def test_an_operator_only_episodes_picture_is_private(monkeypatch, pictured):
    shot = pictured(None, episode=True)
    handle = _pictures(_console())[shot]
    device = _device(monkeypatch, ACCOUNT_B)
    assert shot not in _pictures(device)
    assert _refused(_call("runtime.media.get", {"handle": handle}, device))


def test_a_device_of_another_account_neither_lists_nor_fetches_the_chats_picture(tmp_path, monkeypatch, pictured):
    """Kill-mutations: admit every log in ``build_media_scope`` -> account B lists A's picture, red;
    answer ``unknown_handle`` for a withheld handle in ``resolve_handle`` -> B's fetch is not 4090, red."""
    shot = pictured(ACCOUNT_A)
    handle = _pictures(_console())[shot]
    device_b = _device(monkeypatch, ACCOUNT_B)
    assert shot not in _pictures(device_b)
    assert _refused(_call("runtime.media.get", {"handle": handle}, device_b))


@pytest.mark.parametrize("owner", [ACCOUNT_A, None], ids=["own", "untagged"])
def test_a_device_lists_and_fetches_its_own_accounts_and_untagged_chats_pictures(tmp_path, monkeypatch, pictured, owner):
    """Kill-mutation: refuse every scoped call in ``chat_owner_refusal`` -> red."""
    shot = pictured(owner)
    device_a = _device(monkeypatch, ACCOUNT_A)
    handle = _pictures(device_a)[shot]
    assert _call("runtime.media.get", {"handle": handle}, device_a)["result"]["handle"] == handle


def test_a_paired_installs_picture_in_another_accounts_chat_is_withheld(tmp_path, monkeypatch, pictured):
    """A picture on another install, forged into A's chat by a dispatch (its ``sender_session_id``).
    Kill-mutation: fold every completion in ``build_media_scope`` (drop the ``chat_admits`` filter) ->
    account B lists and fetches it, red."""
    import hashlib

    from agent_runtime.devices import media_proxy

    pictured(ACCOUNT_A)
    session = "persona_chat_personainst_builder_123456abcdef"  # A's chat, as ``fixture`` names it
    far_bytes = b"\x89PNG\r\n\x1a\n" + b"far" * 30
    far = "sha256:" + hashlib.sha256(far_bytes).hexdigest()
    monkeypatch.setattr("agent_runtime.running_work.dispatch.dispatch_store.db.remote_media_completions", lambda **_k: [
        {"dispatch_id": "d1", "peer_install_id": "install-b", "sender_session_id": session,
         "media": [{"reference": "/far/away/on-b.png", "handle": far, "media_type": "image/png",
                    "size_bytes": len(far_bytes)}]}])
    monkeypatch.setattr(media_proxy, "fetch_remote_artifact", lambda artifact, **_k: far_bytes)
    device_b = _device(monkeypatch, ACCOUNT_B)
    assert "/far/away/on-b.png" not in _pictures(device_b)
    assert _refused(_call("runtime.media.get", {"handle": far}, device_b))
    device_a = _device(monkeypatch, ACCOUNT_A)
    assert _pictures(device_a)["/far/away/on-b.png"] == far
    assert _call("runtime.media.get", {"handle": far}, device_a)["result"]["handle"] == far
