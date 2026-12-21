"""Small models on this device: text embeddings from small ONNX models on the speech pack's onnxruntime.

The door of the fork feature ``local-inference``: the serve's RPC methods and every other fork feature import only
the names in ``__all__``.

``runtime.embed.texts`` (bge-small-en-v1.5, int8). Contract: ``docs/agent-runtime-harness/runtime-local-inference-methods.md``. Plans: launcher
``docs/messaging/planned/LOCAL_SEMANTIC_INDEX_2026-10-27.md`` S2 and
``docs/posts/planned/CLIENT_TAGGER_OPTIONAL_2026-10-27.md`` S0.

- ``models``: the local-inference model table (files, dimensions), the typed refusal, and model-folder lookup and
  inspection; no loader, no network.
- ``wordpiece``: the pure-Python BERT WordPiece tokenizer that the bge embedding model reads.
- ``runners``: loads and runs the onnxruntime sessions: the bge text embedder.
- ``service``: answers embed requests: checks params, caches loaded models and encodes vectors.

Nothing here downloads: the Launcher installs a model folder and passes ``models_dir``.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

_LAZY_EXPORTS: dict[str, str] = {
    "local_inference_service": "agent_runtime.local_inference.service:service",
    "LocalInferenceRefused": "agent_runtime.local_inference.models",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
