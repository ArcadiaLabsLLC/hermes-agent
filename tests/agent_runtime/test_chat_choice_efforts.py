"""G9 B13. The scoped models RPC and the selection writer use the provider's own effort ladder."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from types import SimpleNamespace

import pytest

from agent_runtime.chat_settings import model_key
from agent_runtime.chat_verbs import operator_session_models as models
from agent_runtime.providers import record_control_catalog
from agent_runtime.serve import release_all
from tests.agent_runtime.test_chat_list_moves_push import _Watcher
from tests.agent_runtime.placed_agent import OWNER, OTHER, chat_head  # noqa: F401  (fixtures)
from tests.agent_runtime.test_operator_session_inspection import inspect, target
from tests.agent_runtime.test_operator_session_models import PROVIDER, catalog, choose, effort, stored  # noqa: F401
from tests.agent_runtime.placed_agent import placed_agent, qa_persona  # noqa: F401  (fixtures)


def _choices(result):
    return {row["id"]: row["reasoning_capabilities"] for row in result["facts"]["models"]}


def test_a_read_uses_each_routes_catalog_once_and_does_not_reuse_it(placed_agent, monkeypatch):
    from agent_runtime import upstream_doors
    from agent_runtime.agents import PersonaInstanceStore

    params = target(placed_agent["persona_instance_id"])
    instance = PersonaInstanceStore().get(params["persona_instance_id"])
    endpoint = "https://example.invalid/v1"
    inventory = {"providers": [
        {"slug": "test-endpoint", "is_user_defined": True, "api_url": endpoint,
         "models": ["first", "second", "hidden"], "unavailable_models": ["hidden"]},
        {"slug": "elsewhere", "is_user_defined": True, "api_url": "https://other.invalid/v1",
         "models": ["first"]},
        {"slug": "openai-codex", "models": ["unreported"]},
        {"slug": "absent", "models": ["first"], "authenticated": False},
    ]}
    monkeypatch.setattr(models, "operator_model_inventory", lambda _: inventory)
    with models._model_profile(instance):
        record_control_catalog("custom", [
            {"id": "first", "supported_reasoning_levels": ["high", "low", "future"],
             "default_reasoning_level": "high"},
            {"id": "second", "supported_reasoning_levels": []},
        ], base_url=endpoint)
    loaded = []
    load = upstream_doors.reasoning_caps_disk_load

    def read(key):
        loaded.append(key)
        return load(key)

    monkeypatch.setattr(upstream_doors, "reasoning_caps_disk_load", read)
    result = inspect("models", params)["result"]
    rows = _choices(result)
    first = rows[model_key(PROVIDER, "first")]
    assert len(rows) == 4
    assert first["provider"] == PROVIDER and first["model"] == "first"
    assert first["state"] == "supported" and first["levels"] == ["low", "high"]
    assert first["unrecognised_levels"] == ["future"] and first["provider_default_effort"] == "high"
    assert rows[model_key(PROVIDER, "second")]["state"] == "unsupported"
    assert rows[model_key(PROVIDER, "second")]["levels"] == []
    unknown = rows[model_key("openai-codex", "unreported")]
    assert unknown["state"] == "unknown" and unknown["levels"] is None
    assert rows[model_key("custom:elsewhere", "first")]["source"] == "provider_profile"
    assert len(loaded) == len(set(loaded))
    inventory["providers"][0]["api_url"] = "https://changed.invalid"
    later = inspect("models", params)["result"]
    assert later["read_revision"] > result["read_revision"]
    assert _choices(later)[model_key(PROVIDER, "first")]["source"] == "provider_profile"


def test_a_selection_tells_only_its_reader_and_returns_refreshed_choices(placed_agent, catalog):
    params = target(placed_agent["persona_instance_id"])
    before = inspect("models", params)["result"]
    reader, other = _Watcher("choice-owner", OWNER), _Watcher("choice-other", OTHER)
    try:
        selected = choose(params)["result"]
        assert selected["read_revision"] > before["read_revision"]
        assert _choices(selected)[model_key(PROVIDER, "first")]["model"] == "first"
        assert choose(params, "stale")["error"]["data"]["reason"] == "model_unavailable"
        assert reader.moves() == [(params["session_id"], "model_changed")]
        assert other.moves() == []
    finally:
        release_all("choice-owner")
        release_all("choice-other")


@pytest.mark.parametrize("condition,reason", [
    ("empty", "sign_in_required"), ("dead", "login_expired"), ("limited", "model_unavailable"),
    ("error", "model_unavailable"), ("stale", "model_unavailable"),
])
def test_a_refused_choice_needs_current_evidence(placed_agent, monkeypatch, condition, reason):
    from agent import credential_pool as credentials
    from hermes_cli import inventory

    params = target(placed_agent["persona_instance_id"])
    before = stored(params)
    row = {"slug": "example", "authenticated": False, "models": ["fresh"]}
    monkeypatch.setattr(inventory, "build_model_options_payload", lambda _: {"providers": [row]})
    real = credentials.load_pool

    def pool(provider, *args, **kwargs):
        if provider != "example":
            return real(provider, *args, **kwargs)
        if condition == "error":
            raise OSError("unreadable")
        entries = [] if condition == "empty" else [SimpleNamespace(
            auth_type=credentials.AUTH_TYPE_OAUTH,
            last_status=credentials.STATUS_DEAD if condition == "dead" else "exhausted")]
        return SimpleNamespace(entries=lambda: entries, has_available=lambda: False)

    monkeypatch.setattr(credentials, "load_pool", pool)
    name = "removed" if condition == "stale" else "fresh"
    response = inspect("model.select", {**params, "scope": "conversation", "model_id": model_key("example", name)})
    assert response["error"]["data"]["reason"] == reason
    assert stored(params) == before


@pytest.mark.parametrize("levels", [["low"], []])
def test_effort_is_validated_on_the_model_under_lease(placed_agent, monkeypatch, levels):
    params = target(placed_agent["persona_instance_id"])
    before = stored(params)
    lease = models.persona_chat_root_lease
    held = False

    @contextmanager
    def changing(*args, **kwargs):
        nonlocal held
        with lease(*args, **kwargs) as lock:
            held = True
            try:
                yield lock
            finally:
                held = False

    read = models.inspect_operator_settings

    def settings(request):
        result = read(request)
        result["model"]["reasoning_capabilities"] = {
            "state": "supported", "levels": levels if held else ["high"]}
        return result

    monkeypatch.setattr(models, "persona_chat_root_lease", changing)
    monkeypatch.setattr(models, "inspect_operator_settings", settings)
    assert effort(params, "high")["error"]["data"]["reason"] == "invalid_reasoning_effort"
    assert stored(params) == before


def test_late_read_keeps_its_earlier_revision(placed_agent, monkeypatch):
    params = target(placed_agent["persona_instance_id"])
    entered, resume = Event(), Event()
    read = models.inspect_operator_settings

    def pause(request):
        result = read(request)
        if not entered.is_set():
            entered.set()
            assert resume.wait(15)
        return result

    monkeypatch.setattr(models, "inspect_operator_settings", pause)
    monkeypatch.setattr(models, "operator_model_inventory", lambda instance: {"providers": []})
    with ThreadPoolExecutor(max_workers=1) as executor:
        slow = executor.submit(inspect, "models", params)
        try:
            assert entered.wait(15)
            later = inspect("models", params)["result"]
        finally:
            resume.set()
        assert slow.result()["result"]["read_revision"] < later["read_revision"]


def test_a_large_catalog_never_hides_whether_the_pick_committed(placed_agent, catalog, monkeypatch):
    params = target(placed_agent["persona_instance_id"])
    original = models.operator_model_inventory

    def enlarged(instance):
        inventory = original(instance)
        return {**inventory, "providers": [*inventory["providers"], {
            "slug": "test-large", "models": ["large"], "model_labels": {"large": "x" * (900 * 1024)}}]}

    monkeypatch.setattr(models, "operator_model_inventory", enlarged)
    assert choose(params)["error"]["data"]["reason"] == "response_too_large"
    # The write precedes the full projection. A refusal from the envelope is not a rollback.
    current = inspect("model.facts", params)["result"]["facts"]
    assert current["current_model_id"] == model_key(PROVIDER, "first")
