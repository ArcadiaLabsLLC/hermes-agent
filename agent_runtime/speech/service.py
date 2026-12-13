"""Bundled Hermes's speech service: one STT model (Whisper or Parakeet TDT, both ONNX) and one voice.

Plan D3 items 1-2 (launcher ``docs/embedded_hermes/planned/``): Eternia downloads speech models into its models
folder and samples the voice; bundled Hermes LOADS the models from explicit local paths and runs inference, served
as ``runtime.speech.*`` (:mod:`agent_runtime.serve.rpc.serve_rpc.speech`). Contract:
``docs/agent-runtime-harness/runtime-speech-methods.md``.

A serve owns one service and hands it to the methods through ``RpcContext.speech``; there is no process-wide
instance. The service composes the model slots (:mod:`.models`), recognition streams (:mod:`.recognition`) and
synthesis (:mod:`.synthesis`) over one lock. No network: a model is only ever named by an absolute local path
(:mod:`.inspection`), and the bundled profile also sets ``HF_HUB_OFFLINE``.
"""

from __future__ import annotations

import time
from concurrent.futures import Future
from typing import Any, Callable

from agent_runtime.providers import ModelAdmission
from agent_runtime.speech.contract import SPEECH_CONTRACT
from agent_runtime.speech.engines import SpeechEngines, configured_paths
from agent_runtime.speech.models import SpeechModels, which_param
from agent_runtime.speech.recognition import Recognition
from agent_runtime.speech.synthesis import Synthesis

__layer__ = "stores"


class SpeechService:
    def __init__(self, *, engines: Any = None, authority: ModelAdmission | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 configured: Callable[[], tuple[Any, Any]] = configured_paths) -> None:
        self.engines = engines or SpeechEngines()
        self._models = SpeechModels(engines=self.engines, authority=authority, configured=configured,
                                    busy=self._busy)
        self._recognition = Recognition(self._models, clock=clock)
        self._synthesis = Synthesis(self._models)

    def _busy(self, kind: str) -> bool:
        return self._recognition.busy() if kind == "stt" else self._synthesis.busy()

    def status(self, params: dict | None = None) -> dict:
        """Both models' state, the open stream count and the admission budget."""
        with self._models.lock:
            models = self._models.status(params)
            return {"contract": SPEECH_CONTRACT, "stt": models["stt"], "tts": models["tts"],
                    "streams": self._recognition.open_count(), "admission": models["admission"]}

    def load(self, params: dict) -> dict:
        results = self._models.load(params)
        return {"contract": SPEECH_CONTRACT, "results": results, **self.status(params)}

    def unload(self, params: dict) -> dict:
        """Drain the selected workers before releasing their model reservations."""
        which = which_param(params)
        with self._models.lock:
            drains = [
                (slot, self._recognition.drain() if slot.kind == "stt" else self._synthesis.drain())
                for slot in self._models.begin_unload(which)
            ]
        for slot, drain in drains:
            drain.result()
            with self._models.lock:
                self._models.finish_unload(slot)
        return self.status()

    def recognize_begin(self, params: dict, *, connection_key: str | None,
                        emit: Callable[[str, dict], bool] | None) -> dict:
        return self._recognition.begin(params, connection_key=connection_key, emit=emit)

    def recognize_push(self, params: dict, *, connection_key: str | None) -> dict:
        return self._recognition.push(params, connection_key=connection_key)

    def recognize_end(self, params: dict, *, connection_key: str | None) -> Future:
        return self._recognition.end(params, connection_key=connection_key)

    def recognize_cancel(self, params: dict, *, connection_key: str | None) -> dict:
        return self._recognition.cancel(params, connection_key=connection_key)

    def synthesize(self, params: dict, *, connection_key: str | None,
                   emit: Callable[[str, dict], bool]) -> Future:
        return self._synthesis.synthesize(params, connection_key=connection_key, emit=emit)

    def cancel_synthesis(self, params: dict, *, connection_key: str | None) -> dict:
        return self._synthesis.cancel(params, connection_key=connection_key)

    def close(self) -> None:
        with self._models.lock:
            self._recognition.end_all()
            self._synthesis.stop_all()
            self._models.close()
        self._recognition.close()
        self._synthesis.close()
