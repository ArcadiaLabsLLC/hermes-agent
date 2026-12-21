"""The speech wire's words: the contract number, the audio formats and limits, and the typed refusal.

Contract: ``docs/agent-runtime-harness/runtime-speech-methods.md``.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import Refusal

__layer__ = "stores"

SPEECH_CONTRACT = 1

#: Input audio: what the Launcher (the voice sampling authority) sends.
INPUT_SAMPLE_RATE = 16000
INPUT_ENCODING = "pcm_s16le"
BYTES_PER_SECOND_IN = INPUT_SAMPLE_RATE * 2  # 32 KB/s — the wire budget the design assumed

#: One pushed chunk, decoded. 2 s of audio; the Launcher sends ~100-250 ms.
MAX_CHUNK_BYTES = 64 * 1024
#: One recognition stream. Dictation is short; this bounds the buffer at 3.84 MB.
MAX_STREAM_SECONDS = 120
#: Audio before the FIRST partial, and new audio between later ones. One Whisper CPU pass costs
#: about 0.5 s whatever the chunk length (Whisper pads to a 30 s window), so the first starts early.
#: How much trailing audio a partial transcribes is the engine's (``stt_engines.SttEngine.partial_window_seconds``).
FIRST_PARTIAL_MS = 300
PARTIAL_INTERVAL_MS = 600
#: Streams open at once, and how long an untouched one lives.
MAX_STREAMS = 4
STREAM_IDLE_SECONDS = 60.0

#: Synthesized audio is pushed in chunks of at most this many raw bytes (base64 adds a third).
OUT_CHUNK_BYTES = 32 * 1024
MAX_TEXT_CHARS = 4000


class SpeechRefused(Refusal):
    """A request the service will not run. ``code`` is the family, ``reason`` the branch point."""

    def __init__(self, reason: str, code: str, message: str = "", **data: Any) -> None:
        super().__init__(message or reason)
        self.reason, self.code, self.data = reason, code, data


def audio_ms(pcm_bytes: int) -> int:
    """Milliseconds of input-format audio in ``pcm_bytes``."""
    return pcm_bytes * 1000 // BYTES_PER_SECOND_IN
