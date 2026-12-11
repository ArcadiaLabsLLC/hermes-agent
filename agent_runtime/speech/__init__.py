"""Speech to text and text to speech on this device: the door of the fork feature ``speech`` (L2).

Upstream code, the serve's ``runtime.speech.*`` methods and every other fork feature import only the names in
``__all__``; the modules here import one another, never this door. Contract:
``docs/agent-runtime-harness/runtime-speech-methods.md``. Its modules:

- ``service``: the speech service: one STT model and one voice, loaded from explicit local paths under the model
  admission authority, streaming recognition over pushed PCM and chunked synthesis.
- ``stt_engines``: the two ONNX STT engines (Whisper, Parakeet TDT), which one a model folder names, and their
  chunked decoders.
- ``onnx_voice``: the Piper and Kokoro voices on onnxruntime.
- ``phonemize``: text to phonemes for those voices, on their downloadable phonemizer artifacts.
- ``text``: numbers spelled as words and text cut into sentences, before phonemizing.

The surface is exported lazily (PEP 562): a phone build switches ``service`` off (``bundled-phone.yaml``), so
importing this door must not load it.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"  # holds no code and imports nothing at load; each name's own module carries its layer

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "SpokenReply": "agent_runtime.speech.spoken_reply",
    "SPEECH_CONTRACT": "agent_runtime.speech.service",
    "SpeechEngines": "agent_runtime.speech.service",
    "SpeechRefused": "agent_runtime.speech.service",
    "SpeechService": "agent_runtime.speech.service",
    "speech_service": "agent_runtime.speech.service:service",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
