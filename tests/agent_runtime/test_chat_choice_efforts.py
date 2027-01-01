"""G9 B13. The scoped models RPC and the selection writer use the provider's own effort ladder."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event


from agent_runtime.chat_settings import model_key
from agent_runtime.chat_verbs import operator_session_models as models
from agent_runtime.providers import record_control_catalog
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
