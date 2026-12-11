"""Local transcription: the confident-segment join of upstream's Whisper engine.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-LOCAL-TRANSCRIPTION-PUBLISHES-ITS-CONFIDENT-TEXT-JOIN``
"""

from __future__ import annotations

__layer__ = "models"
__all__ = [
    "whisper_confident_text",
]


def whisper_confident_text(segments, local_cfg: dict) -> str:
    """``speech.transcription.local._join_confident_segments`` — upstream's silence-hallucination
    gate over faster-whisper segments. Read by ``agent_runtime.speech`` over the ONNX Whisper
    engine's segments (``speech.stt_engines.WhisperSegment``, the same three fields)."""
    from speech.transcription.local import _join_confident_segments

    return _join_confident_segments(segments, local_cfg)
