"""The two model slots (one STT model, one voice): resolving their paths, their status, load, unload and eviction.

Every load is admitted through the model admission authority (:mod:`agent_runtime.local_llm.model_admission`),
which may evict an IDLE model for another; whether a slot is busy is the service's answer (``busy``). The slots
and the service's streams share one lock, :attr:`SpeechModels.lock`.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import agent_runtime.speech.stt_engines as stt_engines
from agent_runtime.local_llm import AdmissionRefused, ModelAdmission, admission
from agent_runtime.install_roots import engine_door
from agent_runtime.speech.contract import INPUT_ENCODING, INPUT_SAMPLE_RATE, SpeechRefused
from agent_runtime.speech.inspection import inspect_stt, inspect_tts, local_path, unavailable

__layer__ = "stores"

STT_HOLDER = "speech:stt"
TTS_HOLDER = "speech:tts"

#: Estimated resident bytes per byte on disk, and fixed runtime overhead, for a voice (measured on the CPU
#: path in the contract doc; an estimate, so it rounds up). Each STT engine carries its own figures
#: (``stt_engines.STT_ENGINES``).
_TTS_DISK_FACTOR = 1.5
_TTS_OVERHEAD = 64 * 1024 * 1024

#: The keys of an ``unavailable`` inspection a refused load passes on.
_REFUSAL_KEYS = ("missing", "engine", "engine_problem", "model_type", "voice_family", "presets")


@dataclass
class Slot:
    kind: str
    holder: str
    state: str = "unloaded"  # unloaded | loading | loaded | unloading
    path: Path | None = None
    model: Any = None
    reserved: int = 0
    error: dict | None = None
    unloaded_reason: str | None = None
    sample_rate: int | None = None
    engine: str | None = None
    preset: str | None = None  # tts: the Kokoro preset loaded (None for Piper)
    presets: list[str] = field(default_factory=list)  # tts: the presets that voice carries


def which_param(params: dict) -> str:
    """``which``: ``stt``, ``tts`` or ``both`` (the default)."""
    which = params.get("which", "both")
    if which not in ("stt", "tts", "both"):
        raise SpeechRefused("which_invalid", "invalid_params", "which must be stt, tts or both")
    return which


def _preset(params: dict) -> str | None:
    """``tts_preset``: a Kokoro voice preset name (status lists them as ``tts.presets``)."""
    value = params.get("tts_preset")
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise SpeechRefused("tts_preset_invalid", "invalid_params", "tts_preset must be a non-empty string")
    return value


def _estimate(kind: str, disk_bytes: int, engine: str | None = None) -> int:
    if kind == "stt":
        figures = stt_engines.STT_ENGINES[engine or stt_engines.WHISPER]
        return int(disk_bytes * figures.disk_factor) + figures.overhead_bytes
    return int(disk_bytes * _TTS_DISK_FACTOR) + _TTS_OVERHEAD


def least_bytes(kind: str, disk_bytes: int) -> int:
    """The least a model of that size needs loaded: which STT engine runs it is only known from its folder."""
    engines = stt_engines.STT_ENGINES if kind == "stt" else (None,)
    return min(_estimate(kind, disk_bytes, engine) for engine in engines)


class SpeechModels:
    """The STT and TTS slots. ``busy(kind)`` says whether a slot's model is in use (streams, synthesis)."""

    def __init__(self, *, engines: Any, authority: ModelAdmission | None,
                 configured: Callable[[], tuple[Any, Any]], busy: Callable[[str], bool]) -> None:
        self.engines = engines
        self._authority = authority
        self._configured = configured
        self._busy = busy
        self.lock = threading.RLock()
        self.stt = Slot("stt", STT_HOLDER)
        self.tts = Slot("tts", TTS_HOLDER)

    @property
    def authority(self) -> ModelAdmission:
        return self._authority if self._authority is not None else admission()

    def slots(self, which: str = "both") -> tuple[Slot, ...]:
        return tuple(slot for slot in (self.stt, self.tts) if which in (slot.kind, "both"))

    # ── resolution + status ─────────────────────────────────────────────

    def _resolve(self, params: dict) -> tuple[Path | None, Path | None, dict]:
        """Absolute paths for the two models, from params, else from config. Nothing is fetched."""
        notes: dict = {}
        models_dir = params.get("models_dir")
        base = local_path(models_dir) if models_dir is not None else None
        if models_dir is not None and base is None:
            raise SpeechRefused("models_dir_invalid", "invalid_params", "models_dir must be an absolute path")
        configured_stt, configured_tts = self._configured()

        def pick(name: str, value: Any, fallback: Any, suffix: str = "") -> Path | None:
            if value is None:
                value = fallback
                if value is None:
                    return None
            if not isinstance(value, str) or not value.strip() or "\0" in value:
                raise SpeechRefused(f"{name}_invalid", "invalid_params", f"{name} must be a non-empty string")
            path = local_path(value)
            if path is not None:
                return path
            if base is not None and Path(value).name == value and value not in (".", ".."):
                return base / (value + suffix if suffix and not value.endswith(suffix) else value)
            notes[name] = "model_not_local"
            return None

        stt = pick("stt_model", params.get("stt_model"), configured_stt)
        tts = pick("tts_voice", params.get("tts_voice"), configured_tts, ".onnx")
        return stt, tts, notes

    def _inspect(self, slot: Slot, path: Path | None, note: str | None, preset: str | None = None) -> dict:
        if note:
            return unavailable(note, None)
        if slot.kind == "stt":
            return inspect_stt(path, importable=self.engines.stt_importable)
        return inspect_tts(path, engine_ok=self.engines.tts_importable(), preset=preset)

    def _slot_view(self, slot: Slot, params: dict) -> dict:
        engine = slot.engine or (stt_engines.WHISPER if slot.kind == "stt" else "onnxruntime")
        if slot.state in ("loaded", "loading", "unloading"):
            view = {"state": slot.state, "reason": None, "model_path": str(slot.path)}
            if slot.kind == "tts":
                view.update(preset=slot.preset, presets=list(slot.presets))
        else:
            stt, tts, notes = self._resolve(params)
            path = stt if slot.kind == "stt" else tts
            view = self._inspect(slot, path, notes.get("stt_model" if slot.kind == "stt" else "tts_voice"),
                                 _preset(params) if slot.kind == "tts" else None)
            if slot.error is not None and view["state"] == "available":
                view.update(state="unavailable", reason=slot.error["reason"], error=slot.error)
        view.update(engine=view.get("engine") or engine, reserved_bytes=slot.reserved,
                    unloaded_reason=slot.unloaded_reason)
        if slot.kind == "stt":
            view.update(device="cpu", compute_type="int8", input_sample_rate=INPUT_SAMPLE_RATE,
                        input_encoding=INPUT_ENCODING)
        else:
            view.setdefault("sample_rate", slot.sample_rate)
        return view

    def status(self, params: dict | None = None) -> dict:
        """Both slots' views and the admission budget (caller holds the lock)."""
        params = params or {}
        return {"stt": self._slot_view(self.stt, params), "tts": self._slot_view(self.tts, params),
                "admission": self.authority.status()}

    # ── load / unload ───────────────────────────────────────────────────

    def load(self, params: dict) -> dict:
        """Each slot ``which`` names, loaded from its resolved path: its result by kind."""
        which = which_param(params)
        # MUTATION: leave the check to the import and test_a_damaged_speech_engine_says_so loads as if it were fine.
        engine_door.refusal("onnxruntime")  # checked here, outside the lock; the slot's view then says what is wrong
        stt_path, tts_path, notes = self._resolve(params)
        preset = _preset(params)
        paths = {"stt": (stt_path, notes.get("stt_model"), None), "tts": (tts_path, notes.get("tts_voice"), preset)}
        return {slot.kind: self._load_slot(slot, *paths[slot.kind]) for slot in self.slots(which)}

    def _load_slot(self, slot: Slot, path: Path | None, note: str | None, preset: str | None = None) -> dict:
        """``preset`` omitted keeps a loaded voice's preset; another preset of it is a reload."""
        with self.lock:
            if slot.state == "loading":
                return {"state": "loading", "reason": "load_in_progress"}
            if slot.state == "unloading":
                return {"state": "refused", "reason": "unload_in_progress"}
            already_loaded = slot.state == "loaded"
            if already_loaded and slot.path == path and preset in (None, slot.preset):
                return {"state": "loaded", "reason": None}
            if already_loaded and self._busy(slot.kind):
                return {"state": "refused", "reason": "model_in_use"}
            view = self._inspect(slot, path, note, preset)
            if view["state"] != "available":
                return {"state": "unavailable", "reason": view["reason"],
                        **{k: v for k, v in view.items() if k in _REFUSAL_KEYS}}
            if already_loaded:
                self._drop(slot, "replaced")
            slot.state, slot.path, slot.error, slot.engine = "loading", path, None, view.get("engine")
        estimate = _estimate(slot.kind, view["disk_bytes"], view.get("engine"))
        try:
            self.authority.reserve(slot.holder, kind=slot.kind, resource="ram", bytes=estimate,
                                   evict=lambda s=slot: self._evict(s))
        except AdmissionRefused as refusal:
            with self.lock:
                slot.state, slot.path = "unloaded", None
            return {"state": "refused", "reason": refusal.reason, **refusal.details}
        try:
            if slot.kind == "stt":
                model = self.engines.load_stt(path, device="cpu", compute_type="int8")
            else:
                model = self.engines.load_tts(path, preset=view.get("preset"))
        except Exception as exc:  # a load failure is a typed state, never a raise
            self.authority.release(slot.holder)
            with self.lock:
                slot.state, slot.path, slot.model, slot.reserved = "unloaded", None, None, 0
                slot.error = {"reason": "load_failed", "error_class": type(exc).__name__}
            return {"state": "unavailable", "reason": "load_failed", "error_class": type(exc).__name__}
        with self.lock:
            slot.model, slot.state, slot.reserved, slot.unloaded_reason = model, "loaded", estimate, None
            slot.sample_rate = view.get("sample_rate")
            if slot.kind == "tts":
                slot.preset, slot.presets = view.get("preset"), list(view.get("presets") or [])
            self.mark_idle(slot)
        return {"state": "loaded", "reason": None, "reserved_bytes": estimate}

    def mark_idle(self, slot: Slot) -> None:
        """Tell the authority whether a loaded slot is evictable now (caller holds the lock)."""
        if slot.state == "loaded":
            self.authority.mark(slot.holder, idle=not self._busy(slot.kind))

    def _drop(self, slot: Slot, reason: str) -> None:
        if slot.kind == "tts" and slot.model is not None:
            try:
                self.engines.unload_tts()
            except Exception:  # the reference is dropped either way
                pass
        slot.model, slot.state, slot.path, slot.reserved = None, "unloaded", None, 0
        slot.preset, slot.presets = None, []
        slot.unloaded_reason = reason
        self.authority.release(slot.holder)

    def _evict(self, slot: Slot) -> None:
        """The admission authority's evictor: unload an IDLE model, refuse a busy one."""
        with self.lock:
            if slot.state == "unloading" or self._busy(slot.kind):
                raise RuntimeError(f"speech {slot.kind} model is in use")
            if slot.state == "loaded":
                self._drop(slot, "evicted")

    def begin_unload(self, which: str) -> tuple[Slot, ...]:
        """Stop new work on the selected slots before waiting for the workers."""
        slots = self.slots(which)
        for slot in slots:
            if slot.state in ("loading", "unloading"):
                action = "load" if slot.state == "loading" else "unload"
                raise SpeechRefused(f"{action}_in_progress", "conflict", model=slot.kind)
        loaded = tuple(slot for slot in slots if slot.state == "loaded")
        for slot in slots:
            slot.error = None
        for slot in loaded:
            slot.state = "unloading"
        return loaded

    def finish_unload(self, slot: Slot) -> None:
        """Release the reservation after the corresponding worker has drained."""
        self._drop(slot, "unloaded")

    def close(self) -> None:
        """Drop every loaded model (caller holds the lock)."""
        for slot in (self.stt, self.tts):
            if slot.state == "loaded":
                self._drop(slot, "closed")

