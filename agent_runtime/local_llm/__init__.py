"""A chat model on this device: the managed llama server behind ``runtime.local_llama.*``, within the memory it may
take.

The door of the fork feature ``local-llm``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``. Upstream ``hermes_cli.local_runtime`` owns the engine: install
(``binaries``), spawn and restart (``supervisor``/``processes``), GGUF headers (``gguf``), hardware (``hardware``)
and the ``llamacpp`` endpoint (``endpoint``). This feature keeps only what upstream has no equivalent for: the
whole-turn lease, the log cursor, the visibility block, per-model load knobs and generation parameters, the two
gap fallbacks (a user-supplied ``llama-server``, extra model roots), the one memory budget local models share and
the context-floor exemption. No import-time process or filesystem I/O. Its modules:

- ``binding.py``: binds the one local-llama manager per store root, built only by the serve that owns that root's
  socket.
- ``config.py``: validates and stores the adapter's settings document (load knobs, generation parameters, model
  roots).
- ``engine.py``: the adapter's only door into upstream's ``llama-server`` supervisor: writes presets, validates and
  scans models.
- ``manager.py``: the queued ``runtime.local_llama.*`` operations, the whole-turn lease and the log cursor.
- ``provider.py``: the local llama as a provider for personas: its profile, its model-catalog visibility and the
  route one turn runs on.
- ``rpc.py``: registers the ``runtime.local_llama.*`` JSON-RPC methods on the serve.
- ``setup.py``: the local-llama setup verbs: probe the host, list installed runtimes and install through upstream's
  installer.
- ``model_admission.py``: the one memory admission authority that decides whether a local model may load.
- ``model_readiness.py``: the one answer to "could this Hermes run that model", before its download, for every kind.
- ``llama_words.py``: the words the local-llm modules share: the provider id, the floor-exemption turn marker,
  the contract schemas and a saved model's router alias.
- ``managed_local_floor.py``: exempts the managed local llama from the main and auxiliary context-size floors.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "policy"

_LAZY_EXPORTS: dict[str, str] = {
    "admission": "agent_runtime.local_llm.model_admission",
    "AdmissionRefused": "agent_runtime.local_llm.model_admission",
    "allows_aux_floor": "agent_runtime.local_llm.managed_local_floor",
    "allows_main_context": "agent_runtime.local_llm.managed_local_floor",
    "bind_local_llama": "agent_runtime.local_llm.binding:bind",
    "FLOOR_EXEMPTION_REQUESTED_PROVIDER": "agent_runtime.local_llm.llama_words",
    "is_local_llama_provider": "agent_runtime.local_llm.llama_words",
    "local_llama_catalog_visibility": "agent_runtime.local_llm.provider:catalog_visibility",
    "local_llama_construction_kwargs": "agent_runtime.local_llm.provider:construction_kwargs",
    "LOCAL_LLAMA_METHOD_PARAMS": "agent_runtime.local_llm.rpc:METHOD_PARAMS",
    "local_llama_provider_profile": "agent_runtime.local_llm.provider:provider_profile",
    "local_llama_turn_config": "agent_runtime.local_llm.provider:project_config",
    "local_llama_turn_scope": "agent_runtime.local_llm.provider:turn_scope",
    "LocalLlamaError": "agent_runtime.local_llm.config",
    "model_alias": "agent_runtime.local_llm.llama_words",
    "answer_readiness": "agent_runtime.local_llm.model_readiness",
    "unknown_readiness": "agent_runtime.local_llm.model_readiness",
    "saved_model_id": "agent_runtime.local_llm.llama_words",
    "ModelAdmission": "agent_runtime.local_llm.model_admission",
    "PROVIDER_ID": "agent_runtime.local_llm.llama_words",
    "register_local_llama_rpc": "agent_runtime.local_llm.rpc:register",
    "resolve_local_llama": "agent_runtime.local_llm.provider:resolve",
    "shutdown_local_llama": "agent_runtime.local_llm.binding:shutdown",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
