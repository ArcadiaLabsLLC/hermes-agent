"""Text to speech on the loaded voice: audio pushed as base64 PCM chunks, then a summary reply."""

from __future__ import annotations

import base64
import re
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

from agent_runtime.speech.contract import (INPUT_ENCODING, MAX_TEXT_CHARS, OUT_CHUNK_BYTES, SPEECH_CONTRACT,
                                           SpeechRefused)
from agent_runtime.speech.models import SpeechModels

__layer__ = "stores"

MAX_SYNTHESIS_JOBS = 8
_SYNTH_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def _synthesis_id(params: dict) -> str:
    value = params.get("synth_id")
    if not isinstance(value, str) or _SYNTH_ID.fullmatch(value) is None:
        raise SpeechRefused("synth_id_invalid", "invalid_params")
    return value


class Synthesis:
    """Synthesis runs over the TTS slot of ``models``, one at a time on its own pool."""

    def __init__(self, models: SpeechModels) -> None:
        self._models = models
        self._jobs: dict[tuple[str | None, str], threading.Event] = {}
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="speech-tts")

    def busy(self) -> bool:
        return bool(self._jobs)

    def synthesize(self, params: dict, *, connection_key: str | None,
                   emit: Callable[[str, dict], bool]) -> Future:
        text = params.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise SpeechRefused("text_invalid", "invalid_params", f"text must be 1-{MAX_TEXT_CHARS} characters")
        # Existing clients still receive attributed frames when they omit the id.
        synth_id = _synthesis_id(params) if "synth_id" in params else str(uuid.uuid4())
        key = (connection_key, synth_id)
        with self._models.lock:
            if self._models.tts.state != "loaded":
                raise SpeechRefused("model_not_loaded", "conflict", "load the text-to-speech voice first",
                                    model="tts")
            voice = self._models.tts.model
            if key in self._jobs:
                raise SpeechRefused("synth_id_in_use", "conflict", synth_id=synth_id)
            if len(self._jobs) >= MAX_SYNTHESIS_JOBS:
                raise SpeechRefused("too_many_syntheses", "conflict", limit=MAX_SYNTHESIS_JOBS)
            stopped = self._jobs[key] = threading.Event()
            self._models.mark_idle(self._models.tts)
            return self._pool.submit(self._synthesize, voice, text, emit, key, stopped)

    def cancel(self, params: dict, *, connection_key: str | None) -> dict:
        synth_id = _synthesis_id(params)
        with self._models.lock:
            stopped = self._jobs.get((connection_key, synth_id))
            if stopped is not None:
                stopped.set()
        return {"contract": SPEECH_CONTRACT, "synth_id": synth_id, "cancelled": stopped is not None}

    def stop_all(self) -> None:
        for stopped in self._jobs.values():
            stopped.set()

    def drain(self) -> Future:
        self.stop_all()
        return self._pool.submit(lambda: None)

    def _synthesize(self, voice: Any, text: str, emit: Callable[[str, dict], bool],
                    key: tuple[str | None, str], stopped: threading.Event) -> dict:
        synth_id, started = key[1], time.perf_counter()
        seq, total, rate, first_ms = 0, 0, None, None
        try:
            audio = iter(()) if stopped.is_set() else iter(self._models.engines.synthesize(voice, text))
            while not stopped.is_set():
                segment = next(audio, None)
                if segment is None:
                    break
                sample_rate, pcm = segment
                rate = rate or sample_rate
                for offset in range(0, len(pcm), OUT_CHUNK_BYTES):
                    if stopped.is_set():
                        break
                    piece = pcm[offset:offset + OUT_CHUNK_BYTES]
                    if not emit("runtime.speech.synthesize.chunk",
                                {"synth_id": synth_id, "seq": seq, "sample_rate": sample_rate,
                                 "audio": base64.b64encode(piece).decode("ascii")}):
                        stopped.set()
                        break
                    if first_ms is None:
                        first_ms = int((time.perf_counter() - started) * 1000)
                    seq += 1
                    total += len(piece)
            return {"contract": SPEECH_CONTRACT, "synth_id": synth_id, "cancelled": stopped.is_set(),
                    "sample_rate": rate, "channels": 1,
                    "encoding": INPUT_ENCODING, "chunks": seq, "bytes": total,
                    "audio_ms": int(total * 1000 / (2 * rate)) if rate else 0,
                    "first_chunk_ms": first_ms, "elapsed_ms": int((time.perf_counter() - started) * 1000)}
        finally:
            with self._models.lock:
                del self._jobs[key]
                self._models.mark_idle(self._models.tts)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
