"""The local-inference service: params, the model cache, the vector codec.

``embed_texts`` answers ``runtime.embed.texts``; ``readiness`` answers ``runtime.local_models.readiness`` for ``embed``.
The model seam is ``loader(spec, folder)``: it answers a runner with ``embed(texts)``, returning unit-length rows.
The production loader is :func:`agent_runtime.local_inference.runners.load_runner`; tests pass a fake.

Admission: every load reserves its estimate (:func:`_estimate_bytes`) in the process's one model
budget (:mod:`agent_runtime.local_llm.model_admission`) under the spec's ``kind`` (``embed``)
before it touches memory, and releases it when the runner is dropped. An idle runner is evictable:
another model's reservation may unload it; a runner mid-call refuses. A reservation that does not
fit is the ``over_budget`` refusal (code ``conflict``).

Cache: at most :data:`MAX_LOADED` runners stay loaded, least recently used dropped first.
"""

from __future__ import annotations

import base64
import hashlib
import struct
import threading
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Callable, Iterator

from agent_runtime.install_roots import engine_door
from agent_runtime.local_inference.models import (
    EMBED_MODELS,
    LocalInferenceRefused,
    LocalModelSpec,
    absent_engine_modules,
    model_folder,
)
from agent_runtime.local_llm import AdmissionRefused, ModelAdmission, admission, answer_readiness
from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"

__all__ = [
    "LOCAL_INFERENCE_CONTRACT",
    "MAX_TEXTS",
    "LocalInferenceService",
    "encode_vector",
    "service",
    "set_service",
]

LOCAL_INFERENCE_CONTRACT = 1
MAX_TEXTS = 64
MAX_TEXT_CHARS = 16_000
MAX_LOADED = 2
#: Admission estimate: resident bytes per byte of model files on disk, plus one onnxruntime
#: session's fixed overhead. An estimate, so it rounds up (int8 weights plus the CPU arena).
_DISK_FACTOR = 2.0
_SESSION_OVERHEAD = 64 * 1024 * 1024
#: Every reservation this service holds is named ``local_inference:<model>:<folder digest>``.
HOLDER_PREFIX = "local_inference:"


def encode_vector(vector: list[float]) -> str:
    """Little-endian float32, base64."""
    return base64.b64encode(struct.pack(f"<{len(vector)}f", *vector)).decode("ascii")


def _texts(params: dict) -> list[str]:
    texts = params.get("texts")
    if not isinstance(texts, list) or not texts:
        raise LocalInferenceRefused("texts_empty", message="texts must be a non-empty list")
    if len(texts) > MAX_TEXTS:
        raise LocalInferenceRefused("texts_too_many", message=f"at most {MAX_TEXTS} texts per call")
    for text in texts:
        if not isinstance(text, str) or "\0" in text:
            raise LocalInferenceRefused("text_invalid", message="each text is a string")
        if len(text) > MAX_TEXT_CHARS:
            raise LocalInferenceRefused("text_too_long", message=f"each text is at most {MAX_TEXT_CHARS} characters")
    return list(texts)


def _holder(spec: LocalModelSpec, folder: Path) -> str:
    return f"{HOLDER_PREFIX}{spec.model}:{hashlib.sha256(str(folder).encode('utf-8')).hexdigest()[:12]}"


def _resident_bytes(disk: int) -> int:
    return int(disk * _DISK_FACTOR) + _SESSION_OVERHEAD


def _estimate_bytes(spec: LocalModelSpec, folder: Path) -> int:
    return _resident_bytes(sum((folder / name).stat().st_size for name in spec.files))


def _checked_rows(rows: Any, count: int, dim: int) -> list[list[float]]:
    rows = [list(row) for row in rows]
    if len(rows) != count or any(len(row) != dim for row in rows):
        raise RuntimeError(f"runner answered {len(rows)} rows, expected {count} of width {dim}")
    return rows


@dataclass
class _Loaded:
    runner: Any
    holder: str
    #: Calls holding this runner right now; a runner in use refuses eviction.
    users: int = 0


class LocalInferenceService:
    def __init__(self, *, loader: Callable[[LocalModelSpec, Path], Any] | None = None,
                 absent_modules: Callable[[], list[str]] = absent_engine_modules,
                 authority: ModelAdmission | None = None) -> None:
        self._loader = loader
        self._absent_modules = absent_modules
        self._authority = authority
        self._lock = threading.Lock()
        self._loaded: OrderedDict[tuple[str, str], _Loaded] = OrderedDict()
        self._run_lock = threading.Lock()
        #: model -> the class of its last failed load, until one succeeds.
        self._load_errors: dict[str, str] = {}

    @property
    def authority(self) -> ModelAdmission:
        return self._authority if self._authority is not None else admission()

    @contextmanager
    def _runner(self, spec: LocalModelSpec, folder: Path) -> Iterator[Any]:
        """A loaded runner held in use (not evictable) for the width of the block."""
        key = (spec.model, str(folder))
        entry = self._load(spec, folder, key)
        try:
            yield entry.runner
        finally:
            with self._lock:
                entry.users -= 1
                if entry.users == 0 and self._loaded.get(key) is entry:
                    self.authority.mark(entry.holder, idle=True)

    def _use(self, entry: _Loaded) -> _Loaded:
        """Under ``_lock``: one more call holds ``entry``."""
        entry.users += 1
        if entry.users == 1:
            self.authority.mark(entry.holder, idle=False)
        return entry

    def _load(self, spec: LocalModelSpec, folder: Path, key: tuple[str, str]) -> _Loaded:
        absent = self._absent_modules()
        if absent:
            left_out = engine_door.refusal(absent[0], check_now=False)
            raise LocalInferenceRefused(
                "engine_missing", "not_found", left_out[1] if left_out else "the speech pack's onnxruntime is not installed",
                modules=absent, **({"engine_problem": left_out[0]} if left_out else {}))
        with self._lock:
            entry = self._loaded.get(key)
            if entry is not None:
                self._loaded.move_to_end(key)
                return self._use(entry)
        holder = _holder(spec, folder)
        try:
            self.authority.reserve(holder, kind=spec.kind, resource="ram", bytes=_estimate_bytes(spec, folder),
                                   evict=partial(self._evict, key))
        except AdmissionRefused as refusal:
            code = "conflict" if refusal.reason == "over_budget" else "handler_failed"
            raise LocalInferenceRefused(refusal.reason, code, f"{spec.model} was not admitted: {refusal}",
                                        **refusal.details) from refusal
        loader = self._loader
        if loader is None:
            from agent_runtime.local_inference.runners import load_runner as loader
        try:
            runner = loader(spec, folder)
        except Exception as exc:  # a load failure is a typed refusal, the class name only
            self.authority.release(holder)
            self._load_errors[spec.model] = type(exc).__name__
            raise LocalInferenceRefused("load_failed", "handler_failed", f"{spec.model} failed to load",
                                        error_class=type(exc).__name__) from exc
        self._load_errors.pop(spec.model, None)
        with self._lock:
            entry = self._loaded[key] = _Loaded(runner, holder)
            self._loaded.move_to_end(key)
            self._use(entry)
            self._trim()
        return entry

    def _trim(self) -> None:
        """Under ``_lock``: drop least-recently-used idle runners past :data:`MAX_LOADED`."""
        idle = [key for key, entry in self._loaded.items() if entry.users == 0]
        while len(self._loaded) > MAX_LOADED and idle:
            dropped = self._loaded.pop(idle.pop(0))
            self.authority.release(dropped.holder)

    def _evict(self, key: tuple[str, str]) -> None:
        """The admission authority's evictor: unload an IDLE runner, refuse one in use."""
        with self._lock:
            entry = self._loaded.get(key)
            if entry is not None and entry.users:
                raise RuntimeError(f"local inference model {key[0]} is in use")
            self._loaded.pop(key, None)

    def readiness(self, params: dict) -> dict:
        """Whether this Hermes could run ``params``' embedding model, with no folder read and no load."""
        return answer_readiness(params, models=EMBED_MODELS, absent_modules=self._absent_modules,
                               estimate=_resident_bytes, authority=self._authority,
                               load_error=self._load_errors.get(str(params.get("model"))))

    def embed_texts(self, params: Any) -> dict:
        params = params if isinstance(params, dict) else {}
        spec, folder = model_folder(params, EMBED_MODELS)
        texts = _texts(params)
        with self._runner(spec, folder) as runner, self._run_lock:
            rows = _checked_rows(runner.embed(texts), len(texts), spec.dim)
        return {"contract": LOCAL_INFERENCE_CONTRACT, "model": spec.model, "dim": spec.dim,
                "encoding": "f32le_base64", "vectors": [encode_vector(row) for row in rows]}


_service_lock = threading.Lock()
_service: LocalInferenceService | None = None


def service() -> LocalInferenceService:
    global _service
    with _service_lock:
        if _service is None:
            _service = LocalInferenceService()
        return _service


def set_service(value: LocalInferenceService | None) -> None:
    global _service
    with _service_lock:
        _service = value


register_process_state(__name__, partial(set_service, None), holds=("_service",))
