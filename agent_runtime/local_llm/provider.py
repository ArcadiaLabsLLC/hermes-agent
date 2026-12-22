"""Persona-facing half: the provider profile, the visibility block, and the turn route.

A persona that picked a local model stores provider ``llamacpp`` (upstream's id) and a preset
UUID (the launcher contract). The pre-2026-09-29 id is no longer read: a row naming it is an
unknown provider, refused. The turn runs on upstream's ``llamacpp``
provider: the endpoint
comes from ``resolve_runtime_provider(requested="llamacpp")`` (the ``server.json`` upstream's
supervisor publishes), under a whole-turn lease (row 12). Row 10 (generation parameters) rides
the agent factory's kwargs; row 21 is the visibility block.

The read projection (``agent_runtime.install_roots.config_read_scope``) pins ``model.context_length`` to the
window the router actually loaded and routes every auxiliary task to that same model. The two
sub-64K floor exemptions (``agent_init.py`` / ``conversation_compression.py``, owner-ruled
KEEP, "configurable floor PR, held") key on exactly that pin.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from agent_runtime.local_llm.llama_words import DISPLAY_NAME, FLOOR_EXEMPTION_REQUESTED_PROVIDER, PROVIDER_ID, is_local_llama_provider, model_alias, saved_model_id
from agent_runtime.local_llm.config import ConfigStore, LocalLlamaError

__layer__ = "stores"

#: The route of the turn on this thread, while it holds its model.
_HELD: ContextVar[dict | None] = ContextVar("hermes_local_llama_held", default=None)


def provider_profile():
    from providers.base import ProviderProfile
    return ProviderProfile(name=PROVIDER_ID, display_name=DISPLAY_NAME, api_mode="chat_completions")


def catalog_visibility():
    from agent_runtime.runtime_config import harness_root_config_path
    config = ConfigStore(harness_root_config_path()).read()
    return {"schema": "hermes.local_llama.catalog/v1", "provider_id": PROVIDER_ID,
            "display_name": DISPLAY_NAME, "configured": bool(config.get("executable_path")),
            "models": [{"model_id": p["model_id"], "display_name": p["display_name"],
                        "context_length": p["load"]["context_size"],
                        "selectable": Path(p["gguf_path"]).is_file(),
                        "unavailable_reason": None if Path(p["gguf_path"]).is_file() else "missing_file"}
                       for p in config.get("presets", [])]}


def _manager(*, root):
    from agent_runtime.install_roots import runs_here

    if not runs_here("agent_runtime.local_llm.manager"):
        raise LocalLlamaError("manager_unavailable", "Local llama is switched off in this bundle", code=-32000)
    from agent_runtime.local_llm.binding import get_manager

    return get_manager(root=root, create=False)


def resolve(model, *, root=None):
    held, model_id = _HELD.get(), saved_model_id(model)
    if held is not None and held["model"] == model_alias(model_id):
        return held
    return _manager(root=root).runtime(model_id)


def project_config(config, runtime):
    parameters = runtime["local_parameters"]
    model = config.get("model")
    model = dict(model) if isinstance(model, dict) else {}
    model.update(provider=runtime["provider"], default=runtime["model"], base_url=runtime["base_url"],
                 context_length=parameters["effective_context_size"])
    config["model"] = model
    # Every auxiliary task inherits the managed model. No credential enters the projection;
    # scoped_runtime_main carries it in memory.
    auxiliary = config.setdefault("auxiliary", {})
    if not isinstance(auxiliary, dict):
        auxiliary = config["auxiliary"] = {}
    for key in set(auxiliary) | {"compression"}:
        if key == "compression" or isinstance(auxiliary.get(key), dict):
            auxiliary[key] = {"provider": "main", "model": runtime["model"], "fallback_chain": [],
                              "context_length": parameters["effective_context_size"]}
    return config


@contextmanager
def _routed(runtime):
    from agent.auxiliary_client import scoped_runtime_main
    from agent_runtime.install_roots import readonly_config_scope
    with scoped_runtime_main(runtime), readonly_config_scope(lambda cfg: project_config(cfg, runtime)):
        yield


@contextmanager
def turn_scope(request, borrow=None):
    """The turn holds its saved model for as long as it runs, and runs on its route (yielded; None for a turn on any
    other provider). ``borrow``: the session owner's way to the serve that holds the manager
    (``serve.lent_local_model``); without it this process is that serve."""
    if not is_local_llama_provider(request.provider):
        yield None
        return
    lease = borrow or _manager(root=request.runtime_root).lease
    with lease(saved_model_id(request.model), request.turn_id or request.session_id or "local-turn",
               request.persona_instance_id or "local-agent") as runtime, _routed(runtime):
        held = _HELD.set(runtime)
        try:
            yield runtime
        finally:
            _HELD.reset(held)


@contextmanager
def prewarm_scope(request):
    if not is_local_llama_provider(request.provider) or not request.prewarm_only:
        yield
        return
    with _routed(resolve(request.model, root=request.runtime_root)):
        yield


def construction_kwargs(runtime):
    if "local_parameters" not in runtime:
        return {}
    generation = runtime["local_parameters"]["generation"]
    return {"requested_provider": FLOOR_EXEMPTION_REQUESTED_PROVIDER, "max_tokens": generation["max_output_tokens"],
            "fallback_model": [], "request_overrides": {"temperature": generation["temperature"],
              "top_p": generation["top_p"], "extra_body": {"top_k": generation["top_k"]}}}
