"""Small local ONNX models on the speech pack's onnxruntime: text embeddings and zero-shot image tags.

``runtime.embed.texts`` (bge-small-en-v1.5, int8) and ``runtime.vision.tag`` (CLIP ViT-B/32,
int8). Contract: ``docs/agent-runtime-harness/runtime-local-inference-methods.md``. Plans: launcher
``docs/messaging/planned/LOCAL_SEMANTIC_INDEX_2026-10-27.md`` S2 and
``docs/posts/planned/CLIENT_TAGGER_OPTIONAL_2026-10-27.md`` S0.

- ``models``: the local-inference model table (files, dimensions), the typed refusal, and model-folder lookup and
  inspection; no loader, no network.
- ``wordpiece``: the pure-Python BERT WordPiece tokenizer that the bge embedding model reads.
- ``clip_bpe``: the pure-Python CLIP byte-level BPE tokenizer that the image-tag model reads.
- ``runners``: loads and runs the onnxruntime sessions: the bge text embedder and the CLIP zero-shot image tagger.
- ``service``: answers embed and tag requests: checks params, caches loaded models and label embeddings, scores and
  encodes vectors.

Nothing here downloads: the Launcher installs a model folder and passes ``models_dir``.
"""

from __future__ import annotations

__layer__ = "lanes"
