"""``runtime.provider.*`` — each method over fakes of the upstream code it wraps (no network).

Every test names its killing mutation; the reds are recorded in the commit
that added the family.
"""

from __future__ import annotations

import json
import queue
import time
from datetime import datetime, UTC

import pytest

from agent_runtime.providers import signin as provider_signin
from agent_runtime.serve_methods import DEFERRED, RpcContext
from agent_runtime.rpc_methods import provider as family
from agent_runtime.serve_methods.serve_rpc.protocol import handler_failed
from tests._downstream.load_wait import wait_for
from agent_runtime.serve_methods import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND
from agent_runtime.serve_methods.serve_rpc import method_names, method_tier

SECRET = "SENTINEL-SECRET-TOKEN"


class _Bounded:
    """The family's handlers as the serve boundary runs them: a typed refusal answers its own error frame."""

    def __init__(self, module):
        self._module = module

    def __getattr__(self, name):
        handler = getattr(self._module, name)
        if not name.startswith("_runtime_"):
            return handler

        def call(rid, *args):
            try:
                return handler(rid, *args)
            except Exception as exc:
                return handler_failed(rid, name, exc)

        return call


family = _Bounded(family)


def _result(frame: dict) -> dict:
    assert "error" not in frame, frame
    assert SECRET not in json.dumps(frame)
    return frame["result"]


def _error(frame: dict) -> dict:
    assert "result" not in frame, frame
    assert SECRET not in json.dumps(frame)
    return frame["error"]


# ── fake sign-in child ───────────────────────────────────────────────────────


class FakeChild:
    def __init__(self, provider: str, flow: str, profile: str | None) -> None:
        self.provider, self.flow, self.profile = provider, flow, profile
        self.out: queue.Queue = queue.Queue()
        self.written: list[str] = []
        self.terminated = False

    def emit(self, **event) -> None:
        self.out.put(json.dumps(event))

    def exit(self) -> None:
        self.out.put(None)

    def lines(self):
        while (line := self.out.get()) is not None:
            yield line

    def write_line(self, text: str) -> None:
        self.written.append(text)

    def terminate(self) -> None:
        self.terminated = True
        self.exit()


#: The serve's sign-in sessions the calls below reach through their context (``RpcContext.provider_signins``).
_ACTIVE: dict = {}
_SIGNIN_CONTEXT = RpcContext(provider_signins=lambda: _ACTIVE["signins"])


@pytest.fixture
def signins(monkeypatch):
    children: list[FakeChild] = []
    clock = {"now": 1000.0}

    def spawn(provider, flow, profile):
        children.append(FakeChild(provider, flow, profile))
        return children[-1]

    # No default-model seeding here (its own test below): it would read a provider catalog.
    registry = provider_signin.ProviderSignIns(spawn=spawn, clock=lambda: clock["now"], signed_in=lambda provider: None)
    monkeypatch.setitem(_ACTIVE, "signins", registry)
    yield children, clock
    for child in children:
        child.exit()


def _poll(login_id: str) -> dict:
    return _result(family._runtime_provider_signin_poll(1, {"login_id": login_id}, _SIGNIN_CONTEXT))


def _await_state(login_id: str, state: str) -> dict:
    return wait_for(lambda: (view := _poll(login_id))["state"] == state and view, 5, what=f"{login_id} reaching {state}")


def _begin(**params) -> dict:
    return family._runtime_provider_signin_begin(1, params, _SIGNIN_CONTEXT)


def test_device_code_sign_in_surfaces_the_verification_then_succeeds(signins):
    """Killing mutation: ``_apply``'s ``code`` arm not setting ``verification_uri`` -> red."""
    children, _ = signins
    view = _result(_begin(provider="nous"))
    assert (view["state"], view["flow"], view["contract"]) == ("starting", "device_code", 1)
    child = children[0]
    child.emit(event="code", verification_uri="https://portal.example/device", user_code="ABCD-1234", home="h")
    view = _await_state(view["login_id"], "awaiting_user")
    assert (view["verification_uri"], view["user_code"], view["needs_code"]) == (
        "https://portal.example/device", "ABCD-1234", False)
    child.emit(event="done", ok=True, access_token=SECRET)
    view = _await_state(view["login_id"], "succeeded")
    assert "error_code" not in view


def test_paste_code_sign_in_needs_complete_and_writes_the_code_to_the_child(signins):
    """Killing mutation: ``complete`` skipping ``child.write_line(code)`` -> red."""
    children, _ = signins
    view = _result(_begin(provider="anthropic"))
    assert view["flow"] == "paste_code"
    children[0].emit(event="code", verification_uri="https://claude.ai/oauth/authorize?x=1", user_code="")
    view = _await_state(view["login_id"], "awaiting_code")
    assert view["needs_code"] is True
    done = _result(family._runtime_provider_signin_complete(1, {"login_id": view["login_id"], "code": "abc#st"}, _SIGNIN_CONTEXT))
    assert done["state"] == "completing" and "abc#st" not in json.dumps(done)
    assert children[0].written == ["abc#st"]
    children[0].emit(event="done", ok=True)
    _await_state(view["login_id"], "succeeded")


def test_complete_is_refused_outside_awaiting_code(signins):
    """Killing mutation: drop the ``state != "awaiting_code"`` guard -> the code reaches a device flow, red."""
    children, _ = signins
    view = _result(_begin(provider="nous"))
    error = _error(family._runtime_provider_signin_complete(1, {"login_id": view["login_id"], "code": "x#y"}, _SIGNIN_CONTEXT))
    assert (error["code"], error["data"]["reason"]) == (ERR_CONFLICT, "login_not_awaiting_code")
    assert children[0].written == []


@pytest.mark.parametrize("code", [None, "", "a\nb", "x" * (family.MAX_CODE_CHARS + 1)])
def test_complete_refuses_a_malformed_code(signins, code):
    """Killing mutation: remove the newline check -> a second stdin line reaches the child, red."""
    view = _result(_begin(provider="anthropic"))
    error = _error(family._runtime_provider_signin_complete(1, {"login_id": view["login_id"], "code": code}, _SIGNIN_CONTEXT))
    assert (error["code"], error["data"]["reason"]) == (ERR_INVALID_PARAMS, "code_invalid")


def test_cancel_kills_the_child_and_is_terminal(signins):
    """Killing mutation: ``cancel`` not calling ``child.terminate()`` -> red."""
    children, _ = signins
    view = _result(_begin(provider="xai-oauth"))
    view = _result(family._runtime_provider_signin_cancel(1, {"login_id": view["login_id"]}, _SIGNIN_CONTEXT))
    assert (view["state"], view["error_code"]) == ("cancelled", "cancelled")
    assert children[0].terminated
    children[0].emit(event="done", ok=True)
    assert _poll(view["login_id"])["state"] == "cancelled"


def test_child_error_codes_are_a_closed_set_and_a_silent_exit_fails(signins):
    """Killing mutation: pass ``event["code"]`` through unfiltered -> the foreign code surfaces, red."""
    children, _ = signins
    first = _result(_begin(provider="nous"))
    children[0].emit(event="error", ok=False, code=SECRET)
    assert _await_state(first["login_id"], "failed")["error_code"] == "login_failed"
    second = _result(_begin(provider="nous"))
    children[1].emit(event="error", ok=False, code="denied")
    assert _await_state(second["login_id"], "failed")["error_code"] == "denied"
    third = _result(_begin(provider="nous"))
    children[2].exit()
    assert _await_state(third["login_id"], "failed")["error_code"] == "login_failed"


def test_an_unfinished_login_expires_at_the_ttl(signins):
    """Killing mutation: remove the TTL check from ``poll`` -> still starting, red."""
    children, clock = signins
    view = _result(_begin(provider="nous"))
    clock["now"] += provider_signin.LOGIN_TTL_SECONDS + 1
    view = _poll(view["login_id"])
    assert (view["state"], view["error_code"]) == ("failed", "expired")
    assert children[0].terminated


def test_begin_refusals(signins):
    """Killing mutation: drop the in-progress scan in ``begin`` -> a second child spawns, red."""
    children, _ = signins
    error = _error(_begin(provider="qwen-oauth"))
    assert (error["code"], error["data"]["reason"]) == (ERR_INVALID_PARAMS, "provider_unsupported")
    error = _error(_begin(provider="nous", flow="browser"))
    assert (error["data"]["reason"], error["data"]["flows"]) == ("flow_unsupported", ["device_code"])
    error = _error(_begin())
    assert error["data"]["reason"] == "provider_required"
    first = _result(_begin(provider="nous", profile="work"))
    error = _error(_begin(provider="nous"))
    assert (error["code"], error["data"]) == (ERR_CONFLICT, {"reason": "login_in_progress", "login_id": first["login_id"]})
    assert [(c.provider, c.profile) for c in children] == [("nous", "work")]


def test_an_unknown_login_id_is_not_found(signins):
    """Killing mutation: the miss raised with family ``conflict`` -> 4090 not 4001, red."""
    error = _error(family._runtime_provider_signin_poll(1, {"login_id": "login_nope"}, _SIGNIN_CONTEXT))
    assert (error["code"], error["data"]["reason"]) == (ERR_NOT_FOUND, "login_not_found")
    error = _error(family._runtime_provider_signin_cancel(1, {}, _SIGNIN_CONTEXT))
    assert error["data"]["reason"] == "login_id_required"


# ── list / usage ─────────────────────────────────────────────────────────────


def test_list_is_the_provider_visibility_envelope(monkeypatch):
    """Killing mutation: ``provider_list`` returning ``{}`` -> the catalog row is gone, red."""
    from agent_runtime.providers import visibility as provider_visibility

    envelope = {"schema": "hermes.provider_visibility/v2", "providers": [],
                "catalog": [{"id": "anthropic", "browser_login": True, "browser_login_methods": ["paste_code"]}]}
    monkeypatch.setattr(provider_visibility, "build_provider_visibility", lambda **_: envelope)
    result = _result(family._runtime_provider_list(1, {}))
    assert result == {"contract": 1, **envelope}


def test_list_runs_real_catalog_offline():
    """Positive control on the real producer. Killing mutation: drop the ``catalog`` block
    from ``build_provider_visibility`` -> KeyError, red."""
    result = _result(family._runtime_provider_list(1, {}))
    assert {row["id"] for row in result["catalog"]} >= {"anthropic", "openai-codex", "nous"}


def _usage_lanes(monkeypatch, **fetches):
    """Stub the usage-lane table's reads (provider id with ``-`` as ``_``) so no read reaches the network."""
    from agent_runtime.providers.usage_lanes import fetch as usage_fetch
    from agent_runtime.providers.usage_lanes import table

    rows = {name.replace("_", "-"): table.UsageLane(fetch=fn) for name, fn in fetches.items()}
    monkeypatch.setattr(usage_fetch, "USAGE_LANES", {**table.USAGE_LANES, **rows})


def test_usage_projects_the_snapshot_and_drops_the_raw_body(monkeypatch):
    """Killing mutation: add ``"raw": snapshot.raw`` to ``_serialize_usage_lane`` -> SECRET on the wire, red."""
    from agent import account_usage

    snapshot = account_usage.AccountUsageSnapshot(
        provider="anthropic", source="oauth_usage_api", fetched_at=datetime(2026, 9, 28, tzinfo=UTC),
        windows=(account_usage.AccountUsageWindow(label="Current session", used_percent=42.0,
                                                  reset_at=datetime(2026, 9, 28, 5, tzinfo=UTC)),),
        details=("Extra usage: 1.00 / 5.00 USD",), raw={"token": SECRET})
    _usage_lanes(monkeypatch, anthropic=lambda: snapshot)
    result = _result(family._runtime_provider_usage(1, {"provider": "Anthropic"}))
    assert result["provider"] == "anthropic"
    assert result["available"] is True
    (window,) = result["windows"]
    reset_at = window.pop("reset_at")  # the one wall-clock normalizer's UTC ``Z`` stamp, same instant
    assert reset_at.endswith("Z") and datetime.fromisoformat(reset_at) == datetime(2026, 9, 28, 5, tzinfo=UTC)
    assert window == {"label": "Current session", "used_percent": 42.0, "detail": None, "scope": "account"}
    assert result["details"] == ["Extra usage: 1.00 / 5.00 USD"]


def test_usage_without_a_source_is_unavailable_and_a_raising_nous_read_names_its_class(monkeypatch):
    """Killing mutation: ``usage_answer`` not catching a raised read -> TimeoutError escapes to handler_failed, red."""

    def boom():
        raise TimeoutError(SECRET)

    _usage_lanes(monkeypatch, nous=boom)
    no_source = _result(family._runtime_provider_usage(1, {"provider": "qwen-oauth"}))
    assert (no_source["available"], no_source["unavailable_reason"]) == (False, "no_usage_source")
    result = _result(family._runtime_provider_usage(1, {"provider": "nous"}))
    assert (result["available"], result["unavailable_reason"], result["failure"]) == (
        False, "usage_read_failed", "TimeoutError")


def test_network_methods_defer_to_the_worker_lane(monkeypatch):
    """Killing mutation: ``_off_reader`` ignoring ``spawn_reply`` -> answered inline, red."""
    _usage_lanes(monkeypatch, openrouter=lambda: None)
    spawned = []
    context = RpcContext(spawn_reply=lambda build: spawned.append(build) or True)
    assert family._runtime_provider_usage(7, {"provider": "openrouter"}, context) is DEFERRED
    assert spawned[0]()["result"]["provider"] == "openrouter"


# ── models (RT-PHONE-PROVIDER-MODELS-FROM-THE-ENGINE) ─────────────────────────

_REGISTRY = {
    "anthropic": {"id": "anthropic", "name": "Anthropic", "models": {"claude-x": {"id": "claude-x"}}},
    "openai": {"id": "openai", "name": "OpenAI", "models": {"gpt-x": {"id": "gpt-x"}}},
    "openrouter": {"id": "openrouter", "name": "OpenRouter", "models": {}},
}


def test_models_answers_only_the_asked_ids_and_an_unknown_id_is_absent(monkeypatch):
    """Killing mutation: ``work`` answering ``{"catalog": registry}`` (the whole registry) -> red."""
    from agent import models_dev

    monkeypatch.setattr(models_dev, "fetch_models_dev", lambda *a, **k: _REGISTRY)
    result = _result(family._runtime_provider_models(1, {"catalog_ids": ["anthropic", "no-such-id", "anthropic"]}))
    assert result == {"contract": 1, "catalog": {"anthropic": _REGISTRY["anthropic"]}}


def test_models_on_an_empty_registry_is_an_empty_catalog(monkeypatch):
    """Killing mutation: drop the ``isinstance(registry.get(cid), dict)`` filter -> KeyError ->
    handler_failed, red."""
    from agent import models_dev

    monkeypatch.setattr(models_dev, "fetch_models_dev", lambda *a, **k: {})
    assert _result(family._runtime_provider_models(1, {"catalog_ids": ["anthropic"]})) == {"contract": 1, "catalog": {}}


def test_models_reads_the_engines_own_models_dev_cache(monkeypatch, tmp_path):
    """Positive control on the real upstream reader: a cold process, a fresh disk cache under the
    bound home, no network. Killing mutation: ``work`` answering ``{"catalog": {}}`` without
    calling ``fetch_models_dev`` -> red."""
    from agent import models_dev

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(models_dev, "_models_dev_cache", {})
    monkeypatch.setattr(models_dev, "_models_dev_cache_time", 0)
    (tmp_path / "models_dev_cache.json").write_text(json.dumps(_REGISTRY), encoding="utf-8")
    result = _result(family._runtime_provider_models(1, {"catalog_ids": ["openai"]}))
    assert result["catalog"] == {"openai": _REGISTRY["openai"]}


@pytest.mark.parametrize("params, reason", [
    ({}, "catalog_ids_required"),
    ({"catalog_ids": "anthropic"}, "catalog_ids_invalid"),
    ({"catalog_ids": [""]}, "catalog_ids_invalid"),
    ({"catalog_ids": [7]}, "catalog_ids_invalid"),
    ({"catalog_ids": [f"p{i}" for i in range(family.MAX_CATALOG_IDS + 1)]}, "catalog_ids_invalid"),
])
def test_models_refuses_malformed_catalog_ids(monkeypatch, params, reason):
    """Killing mutation: drop the ``isinstance(catalog_ids, list)`` check -> a bare string is
    walked as its characters and answered, red (the over-cap row: drop the ``MAX_CATALOG_IDS`` bound)."""
    from agent import models_dev

    monkeypatch.setattr(models_dev, "fetch_models_dev", lambda *a, **k: _REGISTRY)
    error = _error(family._runtime_provider_models(1, params))
    assert (error["code"], error["data"]["reason"]) == (ERR_INVALID_PARAMS, reason)


def test_models_defers_to_the_worker_lane(monkeypatch):
    """Killing mutation: ``_runtime_provider_models`` returning ``_answer(...)`` instead of
    ``_off_reader(...)`` -> answered inline, red."""
    from agent import models_dev

    monkeypatch.setattr(models_dev, "fetch_models_dev", lambda *a, **k: _REGISTRY)
    spawned = []
    context = RpcContext(spawn_reply=lambda build: spawned.append(build) or True)
    assert family._runtime_provider_models(7, {"catalog_ids": ["openai"]}, context) is DEFERRED
    assert spawned[0]()["result"]["catalog"] == {"openai": _REGISTRY["openai"]}


# ── key.set (RT-PHONE-PROVIDER-KEY-SAVED-BY-THE-ENGINE) ───────────────────────

MARKER_KEY = "sk-ant-MARKER-KEY-0123456789-never-in-a-frame"


@pytest.fixture
def key_home(monkeypatch, tmp_path):
    """A fresh, unbound home with no provider key in the process environment."""
    home = tmp_path / "hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    return home


def _rpc(params: dict) -> dict:
    """Through the one dispatcher both transports use, as the local console Eternia is."""
    from agent_runtime.serve_methods import serve_rpc
    from agent_runtime.vocabulary import LOCAL_CONSOLE

    frame = {"jsonrpc": "2.0", "id": 9, "method": "runtime.provider.key.set", "params": params}
    return serve_rpc.handle_request(frame, serve_rpc.RpcContext(caller=LOCAL_CONSOLE))


def test_key_set_saves_an_anthropic_key_the_pool_then_reads(key_home):
    """Killing mutation: ``work`` answering the ack without calling ``set_key`` -> nothing in the
    ``.env`` and an empty pool, red."""
    from agent.credential_pool import load_pool

    result = _result(_rpc({"provider": "Anthropic", "key": MARKER_KEY}))
    # `credential_source`: the first paste's recorded choice (RT-FU-THE-PROVIDER-LIST-GIVES-EVERY-LANE-ITS-READINESS-ACTIVE-ISSUE-AND-ACCESS).
    assert result.pop("credential_source")["chosen"] == "api_key"
    assert result == {"contract": 1, "provider": "anthropic", "label": "ANTHROPIC_API_KEY",
                      "key_var": "ANTHROPIC_API_KEY", "home": str(key_home)}
    assert f"ANTHROPIC_API_KEY={MARKER_KEY}" in (key_home / ".env").read_text(encoding="utf-8")
    assert MARKER_KEY in [entry.access_token for entry in load_pool("anthropic").entries()]


def test_key_set_saves_a_custom_pools_key_as_its_pool_entry(key_home):
    """Killing mutation: pass ``label=None`` to ``set_key`` -> the entry is ``api-key-1``, red."""
    from agent.credential_pool import load_pool

    result = _result(_rpc({"provider": "custom:lab", "key": MARKER_KEY, "label": "lab box"}))
    assert (result["key_var"], result["label"]) == (None, "lab box")
    entries = load_pool("custom:lab").entries()
    assert [(entry.label, entry.access_token) for entry in entries] == [("lab box", MARKER_KEY)]


@pytest.mark.parametrize("provider", ["no-such-provider", "openai-codex"])
def test_key_set_refuses_an_unknown_or_keyless_provider_by_code(key_home, provider):
    """Killing mutation: drop ``no_key_var`` from ``_INVALID_PARAM_REASONS`` -> ``handler_failed``, red."""
    error = _error(_rpc({"provider": provider, "key": MARKER_KEY}))
    assert (error["code"], error["data"]["reason"]) == (ERR_INVALID_PARAMS, "no_key_var")
    assert not (key_home / ".env").exists()


@pytest.mark.parametrize("params, reason", [
    ({"key": MARKER_KEY}, "provider_required"),
    ({"provider": "anthropic"}, "key_invalid"),
    ({"provider": "anthropic", "key": "   "}, "key_invalid"),
    ({"provider": "anthropic", "key": 7}, "key_invalid"),
    ({"provider": "anthropic", "key": "x" * (family.MAX_KEY_CHARS + 1)}, "key_invalid"),
    ({"provider": "anthropic", "key": f"{MARKER_KEY}\nEVIL=1"}, "api_key_control_character"),
    ({"provider": "anthropic", "key": f"{MARKER_KEY}\rEVIL=1"}, "api_key_control_character"),
    ({"provider": "anthropic", "key": f"{MARKER_KEY}\0"}, "api_key_control_character"),
    ({"provider": "anthropic", "key": f"{MARKER_KEY}\u200b"}, "api_key_control_character"),
])
def test_key_set_refuses_a_malformed_key(key_home, params, reason):
    """Killing mutation: store the key unchecked in ``set_key`` (the one key check,
    ``agent_runtime/providers/api_key_check.py``) -> a second ``.env`` line is written, red (the over-long row:
    drop the ``MAX_KEY_CHARS`` bound)."""
    error = _error(_rpc(params))
    assert (error["code"], error["data"]["reason"]) == (ERR_INVALID_PARAMS, reason)
    assert MARKER_KEY not in json.dumps(error)
    assert not (key_home / ".env").exists()


def test_key_set_on_a_phone_with_no_host_store_refuses_rather_than_write_a_plaintext_env(key_home, monkeypatch):
    """Killing mutation: drop the ``host_store.bound()`` check -> saved to a plaintext ``.env``, red."""
    monkeypatch.setattr(family._module, "_on_phone", lambda: True)
    error = _error(_rpc({"provider": "anthropic", "key": MARKER_KEY}))
    assert (error["code"], error["data"]["reason"]) == (ERR_CONFLICT, "host_store_unbound")
    assert not (key_home / ".env").exists()


def test_key_set_on_a_phone_lands_in_the_host_store_and_writes_no_plaintext_env(monkeypatch, tmp_path):
    """The phone shape: a bound host store over the app folder holding the home. Killing mutation:
    drop the bound branch of ``hermes_cli/config.py``'s ``.env`` writer (the ``_host_secrets.write_text``
    fork seam) -> a plaintext ``.env`` at the disk path and an empty slot, red."""
    from agent_runtime.secret_files import unbind_host_store
    from tests.agent_runtime.host_store_fake import FakeHostSecureStore

    app = tmp_path / "app"
    home = app / "hermes"
    home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(family._module, "_on_phone", lambda: True)
    store = FakeHostSecureStore()
    binding = store.bind(profile="phone", store_root=app)
    try:
        result = _result(_rpc({"provider": "anthropic", "key": MARKER_KEY}))
        slot = store.slots.get(binding.slot(home / ".env"))
    finally:
        unbind_host_store()
    assert result["key_var"] == "ANTHROPIC_API_KEY"
    assert slot is not None and f"ANTHROPIC_API_KEY={MARKER_KEY}".encode() in slot
    assert not (home / ".env").exists()
    assert not any(MARKER_KEY.encode() in path.read_bytes() for path in app.rglob("*") if path.is_file())


def test_the_key_is_in_no_reply_refusal_failure_or_log_line(key_home, monkeypatch, caplog):
    """A marker key through every outcome: saved, refused for its shape, refused by the engine,
    refused on an unbound phone and a raise from inside ``set_key`` carrying the key in its text.
    Killing mutations: ``_failed`` adding ``str(exc)`` to its data -> the failure frame, red; the
    ``key_invalid`` refusal adding ``key=key`` -> that refusal, red."""
    import logging


    caplog.set_level(logging.DEBUG)
    frames = [
        _rpc({"provider": "anthropic", "key": MARKER_KEY}),
        _rpc({"provider": "anthropic", "key": f"{MARKER_KEY}\nX"}),
        _rpc({"provider": "openai-codex", "key": MARKER_KEY}),
    ]
    with monkeypatch.context() as phone:
        phone.setattr(family._module, "_on_phone", lambda: True)
        frames.append(_rpc({"provider": "anthropic", "key": MARKER_KEY}))

    def leaky(provider, secret, **kwargs):
        raise RuntimeError(f"write failed for {secret}")

    monkeypatch.setattr("agent_runtime.providers.auth_noninteractive.set_key", leaky)
    frames.append(_rpc({"provider": "anthropic", "key": MARKER_KEY}))
    assert [frame.get("error", {}).get("data", {}).get("reason") for frame in frames] == [
        None, "api_key_control_character", "no_key_var", "host_store_unbound", "handler_failed"]
    assert frames[-1]["error"]["data"]["error_class"] == "RuntimeError"
    for frame in frames:
        assert MARKER_KEY not in json.dumps(frame)
    assert MARKER_KEY not in caplog.text


def test_key_set_defers_to_the_worker_lane(key_home):
    """Killing mutation: ``_runtime_provider_key_set`` returning ``_answer(...)`` instead of
    ``_off_reader(...)`` -> answered inline, red."""
    spawned = []
    context = RpcContext(spawn_reply=lambda build: spawned.append(build) or True)
    assert family._runtime_provider_key_set(7, {"provider": "anthropic", "key": MARKER_KEY}, context) is DEFERRED
    assert not (key_home / ".env").exists()
    assert spawned[0]()["result"]["key_var"] == "ANTHROPIC_API_KEY"


# ── refresh / sign-out ───────────────────────────────────────────────────────


def test_refresh_wraps_auth_refresh_and_reports_its_refusal(monkeypatch):
    """Killing mutation: swallow ``SystemExit`` as success -> refreshed:true on a refusal, red."""
    from hermes_cli import auth_commands

    calls = []
    monkeypatch.setattr(auth_commands, "auth_refresh_command", lambda args: calls.append(vars(args)))
    result = _result(family._runtime_provider_refresh(1, {"provider": "openai-codex", "credential": "2"}))
    assert (result["refreshed"], calls) == (True, [{"provider": "openai-codex", "target": "2"}])

    def refuse(args):
        raise SystemExit("openai-codex has 2 credentials; pass an index")

    monkeypatch.setattr(auth_commands, "auth_refresh_command", refuse)
    error = _error(family._runtime_provider_refresh(1, {"provider": "openai-codex"}))
    assert (error["code"], error["data"]["reason"]) == (ERR_CONFLICT, "refresh_refused")
    assert error["data"]["detail"] == "openai-codex has 2 credentials; pass an index"


@pytest.mark.parametrize(("verb", "command", "reason"), [
    ("_runtime_provider_refresh", "auth_refresh_command", "refresh_refused"),
    ("_runtime_provider_signout", "auth_logout_command", "signout_refused")])
def test_a_refusal_says_the_providers_reason_and_no_secret(monkeypatch, verb, command, reason):
    """KILLING MUTATION: ``ProviderRefused`` keeping ``message`` unmasked -> every planted value on the wire, red."""
    from hermes_cli import auth_commands

    planted = ["sk-" + "ant-api03-" + "Ab1" * 12, "q7" * 14, "hunter2", "path9secret", "login@example.test",
               "ghp_" + "Zz9" * 12]
    key, opaque, password, in_path, email, token = planted

    def refuse(args):
        raise SystemExit(f"The grant for {email} was revoked: {key} {opaque} Bearer {token}\n"
                         f"see https://me:{password}@login.example.test/{in_path}?state={opaque}. Sign in again.")

    monkeypatch.setattr(auth_commands, command, refuse)
    frame = getattr(family, verb)(1, {"provider": "nous"})
    detail = _error(frame)["data"]["detail"]
    assert _error(frame)["data"]["reason"] == reason
    assert detail.startswith("The grant for ") and detail.endswith("Sign in again.")
    assert "https://login.example.test" in detail
    assert [value for value in planted if value in json.dumps(frame)] == []


def test_a_refusals_reason_hides_a_plain_key_however_it_is_written_and_reads_a_whole_page_at_once(monkeypatch):
    """KILLING MUTATIONS: ``_NAMED`` asking for ``": "`` alone (the spellings, red); no ``_READ_CHARS`` bound (the key cut
    by the display bound's page, or the time, red)."""
    from hermes_cli import auth_commands

    def said(text):
        def refuse(args):
            raise SystemExit(text)

        monkeypatch.setattr(auth_commands, "auth_refresh_command", refuse)
        return _error(family._runtime_provider_refresh(1, {"provider": "nous"}))["data"].get("detail") or ""

    key, jwt = "Zx9" + "qT4mB7wLpK2r", ".".join(["eyJ" + "hbGci1" * 6, "eyJ" + "zdWIi2" * 5, "s1gQ"])
    for joined in (" ", ": ", ":", "=", " = ", "='", ' "', ' is ', " ("):
        for word in ("token", "key", "api key", "secret", "password", "credential", "Bearer", "code"):
            assert key not in said(f"The {word}{joined}{key} expired"), (word, joined)
    signed = said(f"Authorization: Bearer {jwt} expired")
    assert "s1g" not in signed and "eyJ" not in signed and signed.endswith("expired")
    assert said("Model gemini-4-carbon-preview-20261101 is unavailable: token 2 of 3") == (
        "Model gemini-4-carbon-preview-20261101 is unavailable: token 2 of 3")
    started = time.perf_counter()
    assert key not in said("x " * 995 + key + "a1-" * 4000)
    assert time.perf_counter() - started < 0.5


def test_refresh_failure_names_the_class_never_the_message(monkeypatch):
    """Killing mutation: report ``str(exc)`` in ``provider_refresh`` -> SECRET on the wire, red."""
    from hermes_cli import auth_commands

    def boom(args):
        raise RuntimeError(f"refresh body {SECRET}")

    monkeypatch.setattr(auth_commands, "auth_refresh_command", boom)
    error = _error(family._runtime_provider_refresh(1, {"provider": "anthropic"}))
    assert error["data"]["reason"] == "refresh_failed"
    error = _error(family._runtime_provider_refresh(1, {"provider": "no-such-provider"}))
    assert (error["code"], error["data"]["reason"]) == (ERR_INVALID_PARAMS, "provider_unknown")


def test_signout_wraps_auth_logout_and_reports_before_and_after(monkeypatch):
    """Killing mutation: ``provider_signout`` not calling ``auth_logout_command`` -> signed_in stays true, red."""
    from hermes_cli import auth, auth_commands

    state = {"logged_in": True}
    calls = []

    def logout(args):
        calls.append(args.provider)
        state["logged_in"] = False

    monkeypatch.setattr(auth_commands, "auth_logout_command", logout)
    monkeypatch.setattr(auth, "get_auth_status", lambda provider: dict(state))
    result = _result(family._runtime_provider_signout(1, {"provider": "nous"}))
    assert (result["was_signed_in"], result["signed_in"], calls) == (True, False, ["nous"])


def test_every_provider_method_is_registered_with_its_tier():
    """Killing mutation: register ``signin.begin`` as ``read`` -> red."""

    tiers = {name: method_tier(name) for name in method_names()}
    assert {name: tier for name, tier in tiers.items() if name.startswith("runtime.provider.")} == {
        "runtime.provider.list": "read", "runtime.provider.usage": "read", "runtime.provider.models": "read",
        "runtime.provider.signin.begin": "console", "runtime.provider.signin.poll": "console",
        "runtime.provider.signin.complete": "console", "runtime.provider.signin.cancel": "console",
        "runtime.provider.reset": "console", "runtime.provider.credential.remove": "console",
        "runtime.provider.refresh": "console", "runtime.provider.signout": "console",
        "runtime.provider.dependency.install": "console", "runtime.provider.pack.activate": "console",
        "runtime.provider.configure": "console", "runtime.provider.source.set": "console",
        "runtime.provider.env_token.remove": "console", "runtime.provider.key.set": "console",
    }


def test_the_contract_publishes_a_reply_budget_for_every_provider_method():
    """``runtime-provider-methods.md`` "Reply budgets" names every registered
    ``runtime.provider.*`` method once — the Launcher derives its waits from it."""
    import re
    from pathlib import Path

    from agent_runtime.serve_methods.serve_rpc import registry

    doc = (Path(__file__).resolve().parents[2] / "docs" / "agent-runtime-harness"
           / "runtime-provider-methods.md").read_text(encoding="utf-8")
    section = doc.split("## Reply budgets", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `(runtime\.provider\.[a-z_.]+)` \|.*\| (\d+) s \|$", section, re.MULTILINE)
    registered = {name for name in registry.method_names() if name.startswith("runtime.provider.")}
    assert registered  # positive control: the family is registered
    assert sorted(name for name, _ in rows) == sorted(registered)


def _configure(params):
    return family._runtime_provider_configure(1, params)


def test_configure_writes_auth_mode_and_selects_the_provider_on_the_bound_home(monkeypatch, tmp_path):
    """RT-PROVIDER-AUTH-MODE-CONFIGURE. Killing mutation: drop ``model.provider`` from the writes ->
    the runtime resolver never reads the mode (it reads ``auth_mode`` only for the selected provider), red."""
    from agent_runtime.providers import account as provider_account

    home = tmp_path / "provider-home"
    home.mkdir()
    (home / "config.yaml").write_text(
        "# keep me\nmodel:\n  default: gpt-5.5\n  provider: openrouter\n", encoding="utf-8")
    monkeypatch.setattr(provider_account, "provider_config_home", lambda: home)

    result = _result(_configure({"provider": "azure-foundry", "auth_mode": "entra_id",
                                 "base_url": "https://x.services.ai.azure.com/models/"}))

    assert (result["auth_mode"], result["needs_key"], result["base_url"]) == (
        "entra_id", False, "https://x.services.ai.azure.com/models")
    text = (home / "config.yaml").read_text(encoding="utf-8")
    assert "# keep me" in text
    from agent_runtime.vocabulary import yaml_io
    model = yaml_io.load(text)["model"]
    assert model == {"default": "gpt-5.5", "provider": "azure-foundry", "auth_mode": "entra_id",
                     "base_url": "https://x.services.ai.azure.com/models"}
    from hermes_cli.runtime_provider import _config_base_url_for_provider
    assert _config_base_url_for_provider(model, "azure-foundry") == "https://x.services.ai.azure.com/models"


def test_configure_refuses_an_undeclared_provider_or_mode_and_writes_nothing(monkeypatch, tmp_path):
    from agent_runtime.providers import account as provider_account

    monkeypatch.setattr(provider_account, "provider_config_home", lambda: tmp_path)
    cases = [({"provider": "openrouter", "auth_mode": "api_key"}, "auth_mode_unsupported"),
             ({"provider": "azure-foundry", "auth_mode": "password"}, "auth_mode_unknown"),
             ({"provider": "azure-foundry"}, "auth_mode_required"),
             ({"provider": "azure-foundry", "auth_mode": "api_key", "base_url": "ftp://x"}, "base_url_invalid")]
    for params, reason in cases:
        error = _error(_configure(params))
        assert (error["code"], error["data"]["reason"]) == (ERR_INVALID_PARAMS, reason)
    assert not (tmp_path / "config.yaml").exists()


def test_a_signed_in_provider_whose_read_failed_says_so(monkeypatch):
    """RT-USAGE-READ-FAILURE-SAYS-NO-USAGE-SOURCE: seen 2026-11-16 with a dead Anthropic token, a signed-in
    account whose usage read failed answered ``no_usage_source`` — the words of a provider with no usage report,
    which Eternia drops. KILLING MUTATION: ``usage_answer`` answering ``no_usage_source`` always -> the
    signed-in Anthropic read answers it, red. A provider off the table, or one signed out, keeps
    ``no_usage_source``."""
    from agent_runtime.providers import account as provider_account
    from agent_runtime.providers.usage_lanes import detect

    _usage_lanes(monkeypatch, anthropic=lambda: None)
    monkeypatch.setattr(provider_account, "_signed_in", lambda provider: True)
    failed = _result(family._runtime_provider_usage(1, {"provider": "anthropic"}))
    assert (failed["available"], failed["unavailable_reason"]) == (False, detect.USAGE_READ_FAILED)
    assert _result(family._runtime_provider_usage(1, {"provider": "qwen-oauth"}))["unavailable_reason"] == (
        detect.USAGE_NO_SOURCE)
    monkeypatch.setattr(provider_account, "_signed_in", lambda provider: False)
    assert _result(family._runtime_provider_usage(1, {"provider": "anthropic"}))["unavailable_reason"] == (
        detect.USAGE_NO_SOURCE)


def test_usage_with_no_provider_answers_only_signed_in_lanes(monkeypatch):
    """``runtime.provider.usage`` with no provider is the ``hermes harness usage`` envelope over the signed-in
    lanes alone, in table order; one lane's raised read fails alone and names only its class.
    KILLING MUTATIONS, each red: ``_runtime_provider_usage`` refusing ``provider_required`` with no provider;
    ``fetch.signed_in_lanes`` dropping the ``_signed_in`` filter (every table lane answers)."""
    from agent import account_usage
    from agent_runtime.providers import account as provider_account

    snapshot = account_usage.AccountUsageSnapshot(
        provider="anthropic", source="oauth_usage_api", fetched_at=datetime(2026, 9, 28, tzinfo=UTC),
        windows=(account_usage.AccountUsageWindow(label="Current session", used_percent=1.0),))

    def broken():
        raise RuntimeError(SECRET)

    def unsigned_lane_must_not_be_read():
        raise AssertionError("a signed-out lane was read")

    _usage_lanes(monkeypatch, anthropic=lambda: snapshot, openrouter=broken,
                 openai_codex=unsigned_lane_must_not_be_read, nous=unsigned_lane_must_not_be_read)
    monkeypatch.setattr(provider_account, "_signed_in", lambda provider: provider in ("anthropic", "openrouter"))

    result = _result(family._runtime_provider_usage(1, {}))
    assert result["schema"] == "hermes.account_usage/v1"
    anthropic, openrouter = result["lanes"]
    assert [anthropic["provider"], openrouter["provider"]] == ["anthropic", "openrouter"]
    assert anthropic["available"] is True
    assert (openrouter["available"], openrouter["unavailable_reason"], openrouter["failure"]) == (
        False, "usage_read_failed", "RuntimeError")


def test_a_paired_device_reads_no_login_email(monkeypatch):
    """The login email is the machine owner's alone: a paired device (a read-tier caller can reach
    ``runtime.provider.usage``, an install read) gets ``account.email`` null on one lane and on every lane of
    the envelope; the machine owner keeps it. KILLING MUTATION: ``owner = True`` in ``_runtime_provider_usage``
    -> the device reads the email, red."""
    from dataclasses import replace

    from agent import account_usage
    from agent_runtime.providers import account as provider_account
    from agent_runtime.vocabulary.callers import CALLER_DEVICE, LOCAL_CONSOLE, RpcCaller

    snapshot = replace(account_usage.AccountUsageSnapshot(
        provider="anthropic", source="oauth_usage_api", fetched_at=datetime(2026, 9, 28, tzinfo=UTC)),
        raw={"account": {"email": "owner@example.test", "organisation": "Org"}})
    _usage_lanes(monkeypatch, anthropic=lambda: snapshot)
    monkeypatch.setattr(provider_account, "_signed_in", lambda provider: provider == "anthropic")
    device = RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="read"))

    one = _result(family._runtime_provider_usage(1, {"provider": "anthropic"}, device))
    every = _result(family._runtime_provider_usage(1, {}, device))
    assert one["account"] == {"email": None, "organisation": "Org", "plan": None}
    assert [lane["account"]["email"] for lane in every["lanes"]] == [None]
    assert "owner@example.test" not in json.dumps([one, every])
    owner = _result(family._runtime_provider_usage(1, {"provider": "anthropic"}, RpcContext(caller=LOCAL_CONSOLE)))
    assert owner["account"]["email"] == "owner@example.test"
    # An organisation named after the login says it too. MUTATION: keep it in ``without_login_email`` and this reddens.
    snapshot.raw["account"]["organisation"] = "owner@example.test's Organization"
    assert _result(family._runtime_provider_usage(1, {"provider": "anthropic"}, device))["account"]["organisation"] is None


def test_a_raised_usage_read_names_its_class(monkeypatch):
    """A read that RAISED answers ``usage_read_failed`` with ``failure`` naming the class, or for an HTTP status
    error the bare status; never the message. KILLING MUTATION: ``usage_answer``'s raised branch answering
    ``no_usage_source`` (or ``usage_failure`` returning ``str(exc)``) -> red."""
    import httpx

    request = httpx.Request("GET", f"https://example.invalid/usage?key={SECRET}")

    def rejected():
        raise httpx.HTTPStatusError(SECRET, request=request, response=httpx.Response(401, request=request))

    _usage_lanes(monkeypatch, anthropic=rejected)
    result = _result(family._runtime_provider_usage(1, {"provider": "anthropic"}))
    assert (result["available"], result["unavailable_reason"]) == (False, "usage_read_failed")
    assert result["failure"] == "HTTP 401 — re-auth may be required"


def test_the_fork_knows_every_provider_upstream_reads_usage_for():
    """The usage-lane table stands in for upstream's private ``_USAGE_FETCHERS`` (nous reads through the
    portal, not a fetcher). An upstream merge that adds or drops a fetcher reds here. KILLING MUTATION: drop
    ``openrouter`` from ``table.USAGE_LANES`` -> red (a signed-in OpenRouter would never be asked its usage)."""
    from agent import account_usage
    from agent_runtime.providers.usage_lanes.table import USAGE_LANES

    assert set(USAGE_LANES) - {"nous"} == set(account_usage._USAGE_FETCHERS)


def test_the_unavailable_reasons_eternia_mirrors_are_the_runtimes():
    """The producer of Eternia's mirror (``tool/test_quality/hermes_mirrors.json``): the words Eternia reads
    for an unavailable usage lane are these constants. Mutation: rename ``USAGE_READ_FAILED`` -> red."""
    from pathlib import Path

    from agent_runtime.providers.usage_lanes import detect

    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "provider_usage_unavailable_reasons.json"
    assert json.loads(fixture.read_text(encoding="utf-8")) == {
        "no_usage_source": detect.USAGE_NO_SOURCE, "usage_read_failed": detect.USAGE_READ_FAILED}


# ── a sign-in gives an install with no default model one (RT-FU-A-PHONE-SIGNED-IN-TO-ONE-PROVIDER-…) ──


def test_a_succeeded_sign_in_and_a_saved_key_each_seed_the_default_model(monkeypatch, key_home):
    """Killing mutations, each red: drop ``self._signed_in(session.provider)`` from ``_pump`` (the
    sign-in seeds nothing); drop the seed call from ``runtime.provider.key.set``'s ``work``."""
    from agent_runtime.providers import default_model as runtime_default_model

    seeded: list[tuple[str, str]] = []

    def seed(provider, *, requested_by, event_log=None):
        seeded.append((provider, requested_by))

    monkeypatch.setattr(runtime_default_model, "seed_default_model_after_signin", seed)  # the sign-in, inside the feature
    children: list[FakeChild] = []

    def spawn(provider, flow, profile):
        children.append(FakeChild(provider, flow, profile))
        return children[-1]

    monkeypatch.setitem(_ACTIVE, "signins", provider_signin.ProviderSignIns(spawn=spawn))
    try:
        view = _result(_begin(provider="nous"))
        children[0].emit(event="done", ok=True, access_token=SECRET)
        _await_state(view["login_id"], "succeeded")
        children[0].exit()
        wait_for(lambda: seeded, 5, what="the default model seeded")
    finally:
        for child in children:
            child.exit()
    assert seeded == [("nous", "runtime.provider.signin")]

    _result(_rpc({"provider": "Anthropic", "key": MARKER_KEY}))
    assert seeded[-1] == ("anthropic", "runtime.provider.key.set")


def test_a_failed_sign_in_seeds_nothing(monkeypatch):
    from agent_runtime.providers import default_model as runtime_default_model

    seeded: list = []
    monkeypatch.setattr(runtime_default_model, "seed_default_model_after_signin",
                        lambda provider, **_k: seeded.append(provider))
    children: list[FakeChild] = []
    monkeypatch.setitem(_ACTIVE, "signins", provider_signin.ProviderSignIns(
        spawn=lambda provider, flow, profile: children.append(FakeChild(provider, flow, profile)) or children[-1]))
    view = _result(_begin(provider="nous"))
    children[0].emit(event="error", code="login_failed")
    _await_state(view["login_id"], "failed")
    children[0].exit()
    time.sleep(0.2)
    assert seeded == []


def test_sign_in_with_no_serve_behind_the_call_is_refused():
    """The sessions are the serve's own (``RpcContext.provider_signins``), never a process registry.

    Killing mutation: ``_signins_or_refuse`` answering a fresh ``ProviderSignIns()`` when the context
    has none -> red.
    """
    error = _error(family._runtime_provider_signin_begin(1, {"provider": "nous"}, RpcContext()))
    assert (error["code"], error["data"]["reason"]) == (ERR_CONFLICT, "service_unavailable")
