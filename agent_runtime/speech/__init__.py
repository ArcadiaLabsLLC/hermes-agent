"""Speech to text and text to speech on this device: the door of the fork feature ``speech`` (L2).

Upstream code, the serve's ``runtime.speech.*`` methods and every other fork feature import only the names in
``__all__``; the modules here import one another, never this door. Contract:
``docs/agent-runtime-harness/runtime-speech-methods.md``. Its modules:

- ``service``: the speech service a serve owns: it composes the slots, streams and synthesis below over one lock.
- ``contract``: the wire's words: contract number, audio formats and limits, and the typed refusal.
- ``models``: the two model slots: path resolution, status, load, unload and eviction under the admission authority.
- ``inspection``: whether a named model can load, typed before any loader runs and with no network.
- ``readiness``: whether this Hermes could run a speech model or voice, before it is downloaded.
- ``recognition``: streaming recognition over pushed PCM: streams, partials and the final text.
- ``synthesis``: text to speech on the loaded voice, pushed as PCM chunks.
- ``spoken_reply``: visible chat text prepared for speech, independent of inference.
- ``spoken_turn``: a persona turn's reply as ``spoken_sentence`` events, the last one ``final``.
- ``engines``: the real engines behind one seam, and the user's speech config.
- ``stt_engines``: the two ONNX STT engines (Whisper, Parakeet TDT), which one a model folder names, and their
  chunked decoders.
- ``onnx_voice``: the Piper and Kokoro voices on onnxruntime.
- ``phonemize``: text to phonemes for those voices, on their downloadable phonemizer artifacts.
- ``voice_call_rules``: Hermes's voice-call rules for a client that owns its own microphone (RT-FU-ETERNIAS-AGENT-
  CALL-CAN-USE-HERMES-OWN-INTERRUPT-RULES).
- ``text``: numbers spelled as words and text cut into sentences, before phonemizing.

The surface is exported lazily (PEP 562): a phone build switches ``service`` off (``bundled-phone.yaml``), so
importing this door must not load it.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"  # holds no code and imports nothing at load; each name's own module carries its layer

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "SPEECH_CONTRACT": "agent_runtime.speech.contract",
    "SpeechEngines": "agent_runtime.speech.engines",
    "SpeechRefused": "agent_runtime.speech.contract",
    "SpeechService": "agent_runtime.speech.service",
    "speech_readiness": "agent_runtime.speech.readiness",
    "SpokenReply": "agent_runtime.speech.spoken_reply",
    "finish_spoken_turn": "agent_runtime.speech.spoken_turn",
    "hear_spoken_delta": "agent_runtime.speech.spoken_turn",
    "open_spoken_turn": "agent_runtime.speech.spoken_turn",
    "call_settings": "agent_runtime.speech.voice_call_rules",
    "RULE_VECTORS_REVISION": "agent_runtime.speech.voice_call_rules",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
