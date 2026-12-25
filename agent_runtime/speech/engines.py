"""The real speech engines behind one seam, and the user's speech config.

Enable, never reimplement: both STT engines load through onnx-asr (:mod:`agent_runtime.speech.stt_engines`), the
Whisper silence gate is upstream's (``upstream_doors.whisper_confident_text``) and a voice runs on the pack's
onnxruntime runner (:mod:`agent_runtime.speech.onnx_voice`). Tests pass a fake with the same methods.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import agent_runtime.speech.stt_engines as stt_engines
from agent_runtime.install_roots import engine_door
from agent_runtime.speech.onnx_voice import load_voice
from agent_runtime.upstream_doors import whisper_confident_text

__layer__ = "stores"


#: What the voice runner imports.
TTS_MODULES = ("onnxruntime", "numpy")


@dataclass(frozen=True)
class _SttModel:
    """A loaded STT model and the engine that decodes it."""

    engine: str
    model: Any


def stt_config() -> dict:
    """The user's ``stt`` section, English unless it says otherwise (owner ruling 1: English first)."""
    try:
        from hermes_cli.config import load_config

        config = dict(load_config().get("stt") or {})
    except Exception:  # an unreadable config is upstream's defaults
        config = {}
    config.setdefault("language", "en")
    return config


def configured_paths() -> tuple[Any, Any]:
    """``stt.local.model`` / ``tts.piper.voice`` from config — used only when they are absolute paths."""
    try:
        from hermes_cli.config import load_config

        config = load_config()
    except Exception:
        return None, None
    stt = ((config.get("stt") or {}).get("local") or {}).get("model")
    tts = ((config.get("tts") or {}).get("piper") or {}).get("voice")
    return stt, tts


class SpeechEngines:
    """The real engines. Both STT engines load CPU int8, the only build the service loads."""

    def stt_importable(self, engine: str = stt_engines.WHISPER) -> bool:
        return stt_engines.engine_importable(stt_engines.STT_ENGINES[engine])

    def tts_importable(self) -> bool:
        return all(engine_door.there(name) for name in TTS_MODULES)

    def load_stt(self, path: Path, *, device: str, compute_type: str) -> Any:
        """The model in ``path`` on the engine its artifact set names (``engine_for``)."""
        engine = stt_engines.engine_for(path).name
        return _SttModel(engine, self._STT_LOADERS[engine](self, path, device, compute_type))

    def transcribe(self, model: Any, pcm: bytes, *, final: bool) -> str:
        # Both engines decode greedily through a chunked runner: a partial and a final agree.
        text = model.model.transcribe(pcm)
        engine_door.did_work("speech")
        return text

    def _load_whisper(self, path: Path, device: str, compute_type: str) -> Any:
        # Upstream's silence-hallucination gate, with the user's ``stt.local`` thresholds.
        local = stt_config().get("local") or {}
        return stt_engines.load_whisper(
            path, keep=lambda segment: bool(whisper_confident_text([segment], local)))

    def _load_parakeet(self, path: Path, device: str, compute_type: str) -> Any:
        return stt_engines.load_parakeet(path)

    def load_tts(self, path: Path, *, preset: str | None = None) -> Any:
        return load_voice(path, preset=preset)

    def unload_tts(self) -> None:
        pass  # the voice object is the whole model: dropping the slot's reference frees it

    def synthesize(self, voice: Any, text: str) -> Iterator[tuple[int, bytes]]:
        for sound in voice.synthesize(text):
            engine_door.did_work("speech")
            yield sound

    #: STT engine name -> its loader (routing is data, not a ladder).
    _STT_LOADERS = {stt_engines.WHISPER: _load_whisper, stt_engines.PARAKEET: _load_parakeet}
