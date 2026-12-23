"""Whether this Hermes could run a speech model or voice, before it is downloaded (``runtime.local_models.readiness``)."""

from __future__ import annotations

import importlib.util

from agent_runtime.local_llm import answer_readiness
from agent_runtime.speech.engines import TTS_MODULES
from agent_runtime.speech.models import least_bytes
from agent_runtime.speech.stt_engines import STT_ENGINES

__layer__ = "stores"

#: Every module a kind's engines import: which engine runs an STT model is only known from its folder.
_MODULES = {"stt": sorted({name for engine in STT_ENGINES.values() for name in engine.modules}),
            "tts": list(TTS_MODULES)}


def speech_readiness(params: dict) -> dict:
    """``params``: ``kind`` (``stt`` or ``tts``), ``model``, optional ``model_bytes``."""
    kind = params["kind"]
    return answer_readiness(
        params, estimate=lambda size: least_bytes(kind, size),
        absent_modules=lambda: [name for name in _MODULES[kind] if importlib.util.find_spec(name) is None])
