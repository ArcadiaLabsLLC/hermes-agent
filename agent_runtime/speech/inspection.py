"""Whether a named model can load: ``available`` or ``unavailable`` + a typed reason, with no loader and no network.

A missing or partial model answers here BEFORE any loader runs, so it can never fall through to a download. A
model is only ever named by an absolute local path: an STT model is a directory (onnx-asr given a model type and an
existing directory never resolves against a Hub) and a voice is an existing ``.onnx``. Which STT engine runs a
model is decided by the folder's artifact set (:func:`agent_runtime.speech.stt_engines.engine_for`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import agent_runtime.speech.stt_engines as stt_engines
from agent_runtime.install_roots import engine_door
from agent_runtime.speech.onnx_voice import (KOKORO_DEFAULT_PRESET, KOKORO_SAMPLE_RATE, KOKORO_VOICES,
                                             kokoro_presets, voice_family)
from agent_runtime.speech.phonemize import artifact_files
from agent_runtime.speech.stt_engines import nonempty

__layer__ = "stores"


def unavailable(reason: str, path: Path | str | None, **extra: Any) -> dict:
    return {"state": "unavailable", "reason": reason, "model_path": None if path is None else str(path), **extra}


def _no_engine(path: Path, engine: str) -> dict:
    """``engine_missing``, with ``engine_problem`` when it is installed and Hermes leaves it out: ``damaged``, ``held``
    (being changed) or ``unverified``."""
    left_out = engine_door.refusal("onnxruntime", check_now=False)
    return unavailable("engine_missing", path, engine=engine, **({"engine_problem": left_out[0]} if left_out else {}))


def local_path(value: Any) -> Path | None:
    """``value`` as an absolute path, or None for anything else."""
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(value.strip()).expanduser()
    return path if path.is_absolute() else None


def inspect_stt(path: Path | None, *, importable: Callable[[str], bool]) -> dict:
    """``available`` or ``unavailable`` + reason for an STT model DIRECTORY: a Whisper or a
    Parakeet TDT int8 ONNX export — the folder's files say which."""
    if path is None:
        return unavailable("model_unset", None)
    engine = stt_engines.engine_for(path)
    if not importable(engine.name):  # before the folder: no download helps until the engine is there
        return _no_engine(path, engine.name)
    if not path.is_dir():
        return unavailable("model_missing", path)
    missing = stt_engines.missing_files(engine, path)
    if missing:
        return unavailable("model_partial", path, missing=missing, engine=engine.name)
    model_type = stt_engines.unsupported_model_type(engine, path)
    if model_type is not None:
        return unavailable("model_unsupported", path, engine=engine.name, model_type=model_type)
    size = sum(f.stat().st_size for f in path.iterdir() if f.is_file())
    return {"state": "available", "reason": None, "model_path": str(path), "disk_bytes": size,
            "engine": engine.name}


def _piper_audio(sidecar: Path) -> tuple[int, bool] | None:
    """A Piper sidecar's sample rate and whether it is phonemized, or None when it is unreadable."""
    try:
        config = json.loads(sidecar.read_text(encoding="utf-8"))
        rate, phonemized = config["audio"]["sample_rate"], config.get("phoneme_type", "espeak") == "espeak"
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return (rate, phonemized) if type(rate) is int and rate > 0 else None


def inspect_tts(path: Path | None, *, engine_ok: bool, preset: str | None = None) -> dict:
    """``available`` or ``unavailable`` + reason for a voice on the pack's onnxruntime runner.

    A Piper voice is ``<voice>.onnx`` + ``.onnx.json``; Kokoro is its ``.onnx`` with
    ``voices-v1.0.bin`` beside it. Either needs its phonemizer artifact beside it
    (:data:`agent_runtime.speech.phonemize.PHONEMIZER_ARTIFACTS`) — checked here, before the
    loader, so a voice without one reads ``phonemizer_missing`` rather than failing to load.

    ``presets`` lists the Kokoro voice presets its voices file carries (``[]`` for Piper) and
    ``preset`` the one a load would use: ``preset`` when given, else Kokoro's default. A preset the
    file does not carry reads ``preset_unknown``; any preset on a Piper voice ``preset_unsupported``.
    """
    if path is None:
        return unavailable("model_unset", None)
    if path.suffix.lower() != ".onnx":
        return unavailable("model_not_local", path)
    if not engine_ok:  # before the folder, as for an STT model
        return _no_engine(path, "onnxruntime")
    sidecar = path.with_name(path.name + ".json")
    family = voice_family(path)
    if family is None and not path.exists():
        return unavailable("model_missing", path)
    companion = (path.parent / KOKORO_VOICES) if family == "kokoro" else sidecar
    missing = [p.name for p in (path, companion) if not nonempty(p)]
    if missing:
        return unavailable("model_partial", path, missing=missing)
    rate, phonemized = KOKORO_SAMPLE_RATE, True
    if family == "piper":
        audio = _piper_audio(sidecar)
        if audio is None:
            return unavailable("model_partial", path, missing=[sidecar.name])
        rate, phonemized = audio
    if phonemized:
        # A voice with no phonemizer cannot say anything: typed, before the loader.
        absent = [p.name for p in artifact_files(family, path) if not nonempty(p)]
        if absent:
            return unavailable("phonemizer_missing", path, missing=absent, voice_family=family)
    presets: list[str] = []
    if family == "kokoro":
        listed = kokoro_presets(companion)
        if listed is None:
            return unavailable("model_partial", path, missing=[companion.name])
        presets = listed
        if preset is not None and preset not in presets:
            return unavailable("preset_unknown", path, voice_family=family, presets=presets)
        preset = preset or KOKORO_DEFAULT_PRESET
    elif preset is not None:
        return unavailable("preset_unsupported", path, voice_family=family, presets=presets)
    return {"state": "available", "reason": None, "model_path": str(path), "voice_family": family,
            "disk_bytes": path.stat().st_size + companion.stat().st_size, "sample_rate": rate,
            "presets": presets, "preset": preset}
