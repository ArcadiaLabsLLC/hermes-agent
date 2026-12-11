"""Streaming recognition over pushed PCM chunks: open streams, previews (partials) and the final text.

A stream belongs to the connection that opened it; partials and the final are pushed to that connection's
emitter. Decoding runs on one single-threaded pool, so a final queued after a preview finds it done.
"""

from __future__ import annotations

import base64
import binascii
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

import agent_runtime.speech.stt_engines as stt_engines
from agent_runtime.speech.contract import (BYTES_PER_SECOND_IN, FIRST_PARTIAL_MS, INPUT_ENCODING, INPUT_SAMPLE_RATE,
                                           MAX_CHUNK_BYTES, MAX_STREAM_SECONDS, MAX_STREAMS, PARTIAL_INTERVAL_MS,
                                           SPEECH_CONTRACT, STREAM_IDLE_SECONDS, SpeechRefused, audio_ms)
from agent_runtime.speech.models import SpeechModels

__layer__ = "stores"


@dataclass
class _Stream:
    stream_id: str
    connection_key: str | None
    emit: Callable[[str, dict], bool] | None
    pcm: bytearray = field(default_factory=bytearray)
    next_seq: int = 0
    opened_at: float = 0.0
    touched_at: float = 0.0
    partial_at_bytes: int = 0
    partial_running: bool = False
    partial_future: Future | None = None
    partials: int = 0
    ended: bool = False


def _chunk(params: dict) -> bytes:
    """The pushed ``audio``, decoded: whole 16-bit samples, at most :data:`MAX_CHUNK_BYTES`."""
    audio = params.get("audio")
    if not isinstance(audio, str) or len(audio) > (MAX_CHUNK_BYTES * 4) // 3 + 4:
        raise SpeechRefused("audio_invalid", "invalid_params", "audio must be base64 PCM, at most "
                            f"{MAX_CHUNK_BYTES} bytes decoded")
    try:
        pcm = base64.b64decode(audio, validate=True)
    except (binascii.Error, ValueError):
        raise SpeechRefused("audio_invalid", "invalid_params", "audio is not valid base64") from None
    if len(pcm) % 2 or len(pcm) > MAX_CHUNK_BYTES:
        raise SpeechRefused("audio_invalid", "invalid_params", "audio must be whole 16-bit samples")
    return pcm


class Recognition:
    """The open streams over the STT slot of ``models``, under its lock."""

    def __init__(self, models: SpeechModels, *, clock: Callable[[], float]) -> None:
        self._models = models
        self._clock = clock
        self._streams: dict[str, _Stream] = {}
        self._jobs: set[Future] = set()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="speech-stt")

    def open_count(self) -> int:
        return len(self._streams)

    def busy(self) -> bool:
        return bool(self._streams or self._jobs)

    def _submit(self, work: Callable, *args: Any) -> Future:
        future = self._pool.submit(work, *args)
        self._jobs.add(future)
        self._models.mark_idle(self._models.stt)
        future.add_done_callback(self._settled)
        return future

    def _settled(self, future: Future) -> None:
        with self._models.lock:
            self._jobs.discard(future)
            self._models.mark_idle(self._models.stt)

    def end_all(self) -> None:
        """End every open stream (caller holds the lock)."""
        for stream in self._streams.values():
            stream.ended = True
        self._streams.clear()

    def drain(self) -> Future:
        self.end_all()
        return self._pool.submit(lambda: None)

    def _sweep(self, now: float) -> None:
        for stream_id in [s for s, st in self._streams.items() if now - st.touched_at > STREAM_IDLE_SECONDS]:
            self._streams.pop(stream_id).ended = True

    def begin(self, params: dict, *, connection_key: str | None, emit: Callable[[str, dict], bool] | None) -> dict:
        rate = params.get("sample_rate", INPUT_SAMPLE_RATE)
        encoding = params.get("encoding", INPUT_ENCODING)
        if rate != INPUT_SAMPLE_RATE or encoding != INPUT_ENCODING:
            raise SpeechRefused("audio_format_unsupported", "invalid_params",
                                f"send {INPUT_ENCODING} mono at {INPUT_SAMPLE_RATE} Hz",
                                sample_rate=INPUT_SAMPLE_RATE, encoding=INPUT_ENCODING)
        if params.get("language", "en") != "en":
            raise SpeechRefused("language_unsupported", "invalid_params", "English only", languages=["en"])
        with self._models.lock:
            if self._models.stt.state != "loaded":
                raise SpeechRefused("model_not_loaded", "conflict", "load the speech-to-text model first",
                                    model="stt")
            now = self._clock()
            self._sweep(now)
            if len(self._streams) >= MAX_STREAMS:
                raise SpeechRefused("too_many_streams", "conflict", limit=MAX_STREAMS)
            stream = _Stream(stream_id=str(uuid.uuid4()), connection_key=connection_key, emit=emit,
                             opened_at=now, touched_at=now)
            self._streams[stream.stream_id] = stream
            self._models.mark_idle(self._models.stt)
            return {"contract": SPEECH_CONTRACT, "stream_id": stream.stream_id, "partials": emit is not None,
                    "sample_rate": INPUT_SAMPLE_RATE, "encoding": INPUT_ENCODING,
                    "max_chunk_bytes": MAX_CHUNK_BYTES, "max_seconds": MAX_STREAM_SECONDS}

    def _stream(self, stream_id: Any, connection_key: str | None) -> _Stream:
        stream = self._streams.get(stream_id) if isinstance(stream_id, str) else None
        if stream is None or stream.connection_key != connection_key:
            raise SpeechRefused("stream_not_found", "not_found",
                                stream_id=stream_id if isinstance(stream_id, str) else None)
        return stream

    def push(self, params: dict, *, connection_key: str | None) -> dict:
        pcm = _chunk(params)
        with self._models.lock:
            stream = self._stream(params.get("stream_id"), connection_key)
            seq = params.get("seq")
            if type(seq) is not int or seq != stream.next_seq:
                raise SpeechRefused("seq_gap", "conflict", expected=stream.next_seq)
            if len(stream.pcm) + len(pcm) > MAX_STREAM_SECONDS * BYTES_PER_SECOND_IN:
                raise SpeechRefused("stream_too_long", "conflict", max_seconds=MAX_STREAM_SECONDS)
            stream.pcm.extend(pcm)
            stream.next_seq += 1
            stream.touched_at = self._clock()
            self._maybe_preview(stream)
            return {"contract": SPEECH_CONTRACT, "stream_id": stream.stream_id, "seq": seq,
                    "audio_ms": audio_ms(len(stream.pcm))}

    def _maybe_preview(self, stream: _Stream) -> None:
        """Queue a partial when enough new audio arrived and none is running (caller holds the lock)."""
        fresh = len(stream.pcm) - stream.partial_at_bytes
        interval = FIRST_PARTIAL_MS if stream.partial_at_bytes == 0 else PARTIAL_INTERVAL_MS
        if stream.emit is None or stream.partial_running or fresh * 1000 < interval * BYTES_PER_SECOND_IN:
            return
        stream.partial_running = True
        stream.partial_at_bytes = len(stream.pcm)
        engine = self._models.stt.engine or stt_engines.WHISPER
        seconds = stt_engines.STT_ENGINES[engine].partial_window_seconds
        whole = seconds is None or len(stream.pcm) <= seconds * BYTES_PER_SECOND_IN
        window = bytes(stream.pcm) if whole else bytes(stream.pcm[-seconds * BYTES_PER_SECOND_IN:])
        stream.partial_future = self._submit(self._partial, stream, window, len(stream.pcm), whole)

    def _partial(self, stream: _Stream, pcm: bytes, total: int, whole: bool) -> tuple[int, str] | None:
        """One preview pass. Returns ``(bytes covered, text)`` when it covered the WHOLE take so far,
        which the final adopts when no audio arrived after it (see :meth:`end`)."""
        try:
            if stream.ended and not whole:
                return None
            with self._models.lock:
                model = self._models.stt.model
            if model is None:
                return None
            text = self._models.engines.transcribe(model, pcm, final=False)
            stream.partials += 1
            stream.emit("runtime.speech.recognize.partial",
                        {"stream_id": stream.stream_id, "index": stream.partials, "text": text,
                         "audio_ms": audio_ms(total)})
            return (total, text) if whole else None
        except Exception:  # a partial is a preview; the final is the answer
            return None
        finally:
            stream.partial_running = False

    def end(self, params: dict, *, connection_key: str | None) -> Future:
        """Close the stream and return a Future for the final result (also pushed as an event)."""
        with self._models.lock:
            stream = self._stream(params.get("stream_id"), connection_key)
            stream.ended = True
            self._streams.pop(stream.stream_id, None)
            model = self._models.stt.model
            ended_at = time.perf_counter()
            pcm = bytes(stream.pcm)
            pending = stream.partial_future if stream.partial_running else None
            return self._submit(self._final, stream, model, pcm, ended_at, pending)

    def _final(self, stream: _Stream, model: Any, pcm: bytes, ended_at: float, pending: Future | None) -> dict:
        try:
            if model is None:
                raise SpeechRefused("model_not_loaded", "conflict", model="stt")
            # The pool is single-threaded, so ``pending`` (queued before this) is already done.
            covered = pending.result() if pending is not None and pending.done() else None
            if covered is not None and covered[0] == len(pcm):
                text, adopted = covered[1], True  # no audio after that pass: a second one adds nothing
            else:
                text = self._models.engines.transcribe(model, pcm, final=True) if pcm else ""
                adopted = False
            result = {"contract": SPEECH_CONTRACT, "stream_id": stream.stream_id, "text": text,
                      "audio_ms": audio_ms(len(pcm)), "partials": stream.partials, "adopted_partial": adopted,
                      "final_latency_ms": int((time.perf_counter() - ended_at) * 1000)}
            if stream.emit is not None:
                stream.emit("runtime.speech.recognize.final", {k: v for k, v in result.items() if k != "contract"})
            return result
        finally:
            with self._models.lock:
                self._models.mark_idle(self._models.stt)

    def cancel(self, params: dict, *, connection_key: str | None) -> dict:
        with self._models.lock:
            stream = self._stream(params.get("stream_id"), connection_key)
            stream.ended = True
            self._streams.pop(stream.stream_id, None)
            self._models.mark_idle(self._models.stt)
            return {"contract": SPEECH_CONTRACT, "stream_id": stream.stream_id, "cancelled": True}

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
