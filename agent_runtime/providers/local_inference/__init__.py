"""Small local ONNX models on the speech pack's onnxruntime: text embeddings.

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

from __future__ import annotations

__layer__ = "lanes"
