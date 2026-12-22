"""A turn on a saved local model, on the session authority: the serve lends it the model for the turn, and its server's
address and key go nowhere the person's chat, shell or devices read. Real turns, as ``test_authority_turn_policy``; the
model server is that file's loopback one, behind a real serve's own manager.
"""

from __future__ import annotations

import functools
import io
import json
import time
import uuid

import pytest

from agent_runtime.local_llm import LocalLlamaError, model_alias
from tests.agent_runtime.test_authority_turn_policy import _Model, persona_turns  # noqa: F401
from tests.agent_runtime.test_authority_turn_requester import _owner, _PEER
from tests.agent_runtime.test_local_llama_adapter import FakeEngine, fixed_admission, gguf, loaded, ready  # noqa: F401
from tests.agent_runtime.test_serve_socket_lane import running_serve

KEY = "local-server-key"


pytestmark = pytest.mark.timeout(180)  # a real gateway start


class _Requests(list):
    """The model's requests, with the turns that held the model as each arrived."""

    def __init__(self, manager):
        super().__init__()
        self.manager, self.holders = manager, []

    def append(self, body):
        self.holders.append([lease["model_id"] for lease in self.manager.status()["active_turns"]])
        super().append(body)


@pytest.fixture
def local(persona_turns, tmp_path, monkeypatch):  # noqa: F811
    """``(authority, model, manager, model_id, runs)``: the agent runs a saved, loaded 8K model, or the one ``runs``
    names; a paid provider is its fallback."""
    from agent_runtime.install_roots import store_root
    from agent_runtime.local_llm import binding
    from agent_runtime.local_llm.manager import LocalLlamaManager
    from agent_runtime.runtime_config import harness_root_config_path
    from hermes_cli.local_runtime import endpoint

    authority, model, _persona = persona_turns
    with running_serve():
        bound = binding._bindings[str(store_root().resolve())]
        manager = bound["manager"] = LocalLlamaManager(store_root(), harness_root_config_path(), "install-test",
                                                       engine_factory=FakeEngine)
        manager.engine.endpoint = lambda: (model.base_url, KEY)
        monkeypatch.setattr(endpoint, "_state_endpoint", lambda: {"base_url": model.base_url, "api_key": KEY})
        model_id = ready(manager, tmp_path)
        manager.config["presets"][0]["generation"].update(temperature=0.3, top_p=0.7, top_k=11, max_output_tokens=777)
        loaded(manager, model_id)
        model.requests = _Requests(manager)
        paid = _Model()
        _choose(authority, model_id, paid)
        yield authority, model, manager, model_id, functools.partial(_choose, authority, paid=paid)
        assert paid.requests == []  # whatever happened to the local model, nothing went to a paid one
        paid.server.shutdown()


def _choose(authority, name, paid):
    (authority.home / "config.yaml").write_text(json.dumps({
        "model": {"provider": "llamacpp", "default": name},
        "agent": {"api_max_retries": 1, "auto_recovery_cycles": 0},  # a dead server fails the turn at once
        "fallback_providers": [{"provider": "custom", "base_url": paid.base_url, "model": "paid", "api_key": "p"}]}),
        encoding="utf-8")


def _held_by(manager, count):
    """The serve hears a closed connection on its own thread."""
    deadline = time.monotonic() + 5
    while len(manager.status()["active_turns"]) != count and time.monotonic() < deadline:
        time.sleep(0.02)
    return len(manager.status()["active_turns"]) == count


def test_a_turn_on_a_saved_local_model(local, tmp_path, caplog):
    """It runs the loaded model with its saved settings, below the context other models need, holds it for exactly the
    turn, and shows its server to no reader; the key is on no disk. Mutations are named beside the code they cut."""
    authority, model, manager, model_id, runs = local
    (tmp_path / "bin").mkdir()
    for identity, name in ((_owner(), model_id), (_PEER, model_alias(model_id))):
        authority.identity = identity
        runs(name)
        asked = len(model.requests)
        model.script = [{"tool": "terminal", "args": {"command": "env"}}, {"text": "all done"}]
        turn = authority.turn("what is around you?")
        assert turn.outcome == "completed", caplog.text[-4000:]
        assert model.requests.holders[asked:] == [[model_id]] * 2
        assert _held_by(manager, 0)
        body = model.requests[asked]
        assert (body["model"], body["temperature"], body["top_p"], body["top_k"]) == (
            model_alias(model_id), 0.3, 0.7, 11)
        assert body.get("max_tokens", body.get("max_completion_tokens")) == 777
        assert "PATH=" in model.tool_results()[-1]
        read = {"shell": model.tool_results()[-1], "events": str(turn.events),
                "chat": str(authority.run(_opened(authority, turn.session_id)))}
        for where, text in read.items():
            assert KEY not in text and model.base_url.removesuffix("/v1") not in text, where
        kept = caplog.text + "".join(path.read_bytes().decode("utf-8", "replace")
                                     for path in authority.home.glob("state.db*"))
        assert KEY not in kept and "all done" in kept
        facts = [event["payload"] for event in turn.events if event.get("type") == "plugin.eternia-harness.turn.facts"]
        assert [(line["model"], line["provider"]) for line in facts] == [
            (manager.config["presets"][0]["display_name"], "llamacpp")]
        assert '"gateway_runtime"' not in kept  # the chat goes on naming its saved model, not this load's address


async def _opened(authority, session_id):
    rpc, _viewer = await authority.client()
    return await rpc("session.resume", session_id=session_id), await rpc("session.list")


@pytest.mark.parametrize("why, words", [("unloaded", "Load the selected local model before sending a message"),
                                        ("deleted", "Load the selected local model before sending a message"),
                                        ("no serve", "Open Eternia on this computer")])
def test_a_local_model_that_cannot_be_lent_refuses_the_turn_in_words(local, monkeypatch, why, words):
    """Nothing is asked of any model, and nothing loads. Mutation: drop the notice in ``_local_model``."""
    from agent_runtime.serve.registry import serve_auth

    authority, model, manager, model_id, runs = local
    if why == "unloaded":
        manager.engine.resident = set()
    elif why == "deleted":
        runs(str(uuid.uuid4()))
    else:
        monkeypatch.setattr(serve_auth, "read_token", lambda root: None)
    turn = authority.turn()
    assert turn.outcome == "failed" and words in str(turn.events)
    assert model.requests == [] and manager.engine.loads == [] and _held_by(manager, 0)


def test_a_local_server_that_dies_fails_the_turn_and_no_paid_model_is_asked(local):
    """Mutation: drop the emptied fallback chain in ``_local_model``."""
    authority, model, manager, _model_id, _runs = local
    model.server.shutdown()
    model.server.server_close()
    assert authority.turn().outcome == "failed" and _held_by(manager, 0)


def test_two_turns_share_a_model_until_the_last_lets_go(local):
    """Mutation: drop the ``connection_holds`` arm of ``_release_subscription``."""
    from agent_runtime.serve import lent_local_model

    _authority, _model, manager, model_id, _runs = local
    with lent_local_model(model_id, "one", "agent") as first:
        with lent_local_model(model_id, "two", "agent") as second:
            assert first == second and _held_by(manager, 2)
        assert _held_by(manager, 1)
        with pytest.raises(LocalLlamaError) as refused:
            manager.submit("unload", {"model_id": model_id})
        assert refused.value.reason == "active_turns"
    assert _held_by(manager, 0)


def _every_call(model, manager):
    """``(model named, turns holding it)`` of every request, a compression's summary included, as they arrive."""
    calls, handler = [], model.server.RequestHandlerClass
    answer = handler.do_POST

    def do_POST(request):
        raw = request.rfile.read(int(request.headers["Content-Length"]))
        calls.append((json.loads(raw)["model"], len(manager.status()["active_turns"])))
        request.rfile = io.BytesIO(raw)
        return answer(request)

    handler.do_POST = do_POST
    return calls


async def _compressed(authority, session_id, refused=False):
    rpc, _viewer = await authority.client()
    now = await rpc("session.resume", session_id=session_id)
    return await rpc("session.mutate", refused=refused, session_id=now["session_id"], request_id=uuid.uuid4().hex,
                     operation="compress", payload={}, expected_revision=now["revision"],
                     expected_generation=now["execution_generation"])


@pytest.mark.parametrize("name", [str, model_alias])
def test_a_long_chat_is_compressed_on_the_lent_model_before_a_turn_and_by_hand(local, monkeypatch, caplog, name):
    """Neither runs inside a turn. Mutations: leave either pass unwrapped in ``local_compression``; drop the scope around
    the summary worker."""
    authority, model, manager, model_id, runs = local

    async def window(*_a, **_k):
        return 8192

    monkeypatch.setattr("agent.model_metadata.get_model_context_length_async", window)
    runs(name(model_id))
    calls, chat = _every_call(model, manager), None
    for full in (False, False, False, True):
        model.script = [{"text": "answer " * 300, "prompt_tokens": 8000 if full else 10}]
        chat = authority.turn("words " * 1500, session_id=chat).session_id
    before = len(calls)
    assert authority.turn("carry on", session_id=chat).outcome == "completed", caplog.text[-4000:]
    assert "Session hygiene: compressed 8 →" in caplog.text and "auto-compress failed" not in caplog.text
    for _ in range(3):
        authority.turn("words " * 1500, session_id=chat)
    assert authority.run(_compressed(authority, chat))["summary"]["headline"].startswith("Compressed: ")
    assert set(calls[before:]) == {(model_alias(model_id), 1)}
    manager.engine.resident = set()
    asked = len(calls)
    refusal = authority.run(_compressed(authority, chat, refused=True))
    assert "Load the selected local model" in str(refusal) and len(calls) == asked
