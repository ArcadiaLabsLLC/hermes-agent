"""Text to speech on the loaded voice: audio pushed as base64 PCM chunks, then a summary reply."""

from __future__ import annotations

import base64
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

from agent_runtime.speech.contract import (INPUT_ENCODING, MAX_TEXT_CHARS, OUT_CHUNK_BYTES, SPEECH_CONTRACT,
                                           SpeechRefused)
from agent_runtime.speech.models import SpeechModels

__layer__ = "stores"


class Synthesis:
    """Synthesis runs over the TTS slot of ``models``, one at a time on its own pool."""

    def __init__(self, models: SpeechModels) -> None:
        self._models = models
        self._active = 0
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="speech-tts")

    def busy(self) -> bool:
        return self._active > 0

    def synthesize(self, params: dict, *, emit: Callable[[str, dict], bool]) -> Future:
        text = params.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise SpeechRefused("text_invalid", "invalid_params", f"text must be 1-{MAX_TEXT_CHARS} characters")
        with self._models.lock:
            if self._models.tts.state != "loaded":
                raise SpeechRefused("model_not_loaded", "conflict", "load the text-to-speech voice first",
                                    model="tts")
            voice = self._models.tts.model
            self._active += 1
            self._models.mark_idle(self._models.tts)
        return self._pool.submit(self._synthesize, voice, text, emit)

    def _synthesize(self, voice: Any, text: str, emit: Callable[[str, dict], bool]) -> dict:
        synth_id, started = str(uuid.uuid4()), time.perf_counter()
        seq, total, rate, first_ms = 0, 0, None, None
        try:
            for sample_rate, pcm in self._models.engines.synthesize(voice, text):
                rate = rate or sample_rate
                for offset in range(0, len(pcm), OUT_CHUNK_BYTES):
                    piece = pcm[offset:offset + OUT_CHUNK_BYTES]
                    if first_ms is None:
                        first_ms = int((time.perf_counter() - started) * 1000)
                    emit("runtime.speech.synthesize.chunk",
                         {"synth_id": synth_id, "seq": seq, "sample_rate": sample_rate,
                          "audio": base64.b64encode(piece).decode("ascii")})
                    seq += 1
                    total += len(piece)
            return {"contract": SPEECH_CONTRACT, "synth_id": synth_id, "sample_rate": rate, "channels": 1,
                    "encoding": INPUT_ENCODING, "chunks": seq, "bytes": total,
                    "audio_ms": int(total * 1000 / (2 * rate)) if rate else 0,
                    "first_chunk_ms": first_ms, "elapsed_ms": int((time.perf_counter() - started) * 1000)}
        finally:
            with self._models.lock:
                self._active -= 1
                self._models.mark_idle(self._models.tts)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
