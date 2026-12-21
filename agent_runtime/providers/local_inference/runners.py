"""The onnxruntime sessions behind the local-inference seam (numpy and Pillow, imported lazily).

Each runner is built from a complete model folder (:func:`agent_runtime.providers.local_inference.models.model_folder`)
and answers plain Python lists, so the service above it never imports numpy and tests replace a
runner with a fake. CPU only, like the speech pack's other engines.

* :class:`BertClsEmbedder` — bge-small-en-v1.5: WordPiece ids, the ``[CLS]`` row of
  ``last_hidden_state``, L2-normalised (bge's own pooling).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from agent_runtime.providers.local_inference.models import LocalModelSpec
from agent_runtime.providers.local_inference.wordpiece import WordPiece

__layer__ = "stores"

__all__ = ["RUNNERS", "BertClsEmbedder", "load_runner"]


def _onnx_session(path: Path) -> Any:
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.log_severity_level = 3
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def _padded_ids(rows: list[list[int]], pad: int) -> tuple[Any, Any]:
    import numpy as np

    width = max(len(row) for row in rows)
    ids = np.full((len(rows), width), pad, dtype=np.int64)
    mask = np.zeros((len(rows), width), dtype=np.int64)
    for index, row in enumerate(rows):
        ids[index, : len(row)] = row
        mask[index, : len(row)] = 1
    return ids, mask


def _unit_rows(matrix: Any) -> list[list[float]]:
    import numpy as np

    matrix = np.asarray(matrix, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return (matrix / np.maximum(norms, 1e-12)).tolist()


def _feeds(session: Any, available: dict[str, Any]) -> dict[str, Any]:
    """Only the inputs the exported graph declares (exports differ on ``token_type_ids`` / masks)."""
    return {item.name: available[item.name] for item in session.get_inputs() if item.name in available}


class BertClsEmbedder:
    def __init__(self, spec: LocalModelSpec, folder: Path) -> None:
        self.tokenizer = WordPiece.from_file(folder / "vocab.txt", max_tokens=spec.max_tokens)
        self.session = _onnx_session(folder / "model_quantized.onnx")

    def embed(self, texts: list[str]) -> list[list[float]]:
        import numpy as np

        ids, mask = _padded_ids([self.tokenizer.encode(text) for text in texts], self.tokenizer.pad)
        feeds = _feeds(self.session, {"input_ids": ids, "attention_mask": mask,
                                      "token_type_ids": np.zeros_like(ids)})
        hidden = self.session.run(None, feeds)[0]
        return _unit_rows(hidden[:, 0, :])


#: ``LocalModelSpec.runner`` -> the class that runs it.
RUNNERS: dict[str, Callable[[LocalModelSpec, Path], Any]] = {
    "bert_cls": BertClsEmbedder,
}


def load_runner(spec: LocalModelSpec, folder: Path) -> Any:
    return RUNNERS[spec.runner](spec, folder)
