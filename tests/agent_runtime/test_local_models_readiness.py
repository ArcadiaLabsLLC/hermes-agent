"""``runtime.local_models.readiness``: Eternia learns whether this Hermes can run a model before downloading it.

Every case goes through the call itself. The hardware probe and every loader raise here: an answer that needed
one would fail.
"""

from __future__ import annotations

import importlib.util

import pytest

from agent_runtime.local_inference import service as inference
from agent_runtime.local_llm import model_admission
from agent_runtime.local_llm.model_admission import ModelAdmission
from agent_runtime.serve_methods import handle_request
from agent_runtime.speech.engines import SpeechEngines
from agent_runtime.speech.service import SpeechService

BGE = "bge-small-en-v1.5"
MiB = 1024 * 1024

pytestmark = pytest.mark.timeout(2, func_only=True)  # the test alone, not the shared conftest imports


def _ask(**params):
    return handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.local_models.readiness", "params": params})


@pytest.fixture
def machine(monkeypatch):
    """``machine(absent=…, ram=…)``: which modules this Hermes lacks, and the model budget it already has, if any."""
    def never(*_args, **_kwargs):
        raise AssertionError("readiness must not load a model or probe the hardware")

    real_find = importlib.util.find_spec
    monkeypatch.setattr(model_admission, "_probe_pools", never)
    inference.set_service(inference.LocalInferenceService(loader=never))

    def arrange(absent=(), ram=None):
        def find(name, *args):
            if name in ("onnxruntime", "numpy", "onnx_asr"):
                return None if name in absent else object()
            return real_find(name, *args)

        monkeypatch.setattr(importlib.util, "find_spec", find)
        monkeypatch.setattr(model_admission, "_admission", None if ram is None else ModelAdmission({"ram": ram}))

    arrange()
    yield arrange
    inference.set_service(None)


@pytest.mark.parametrize("kind, model, module, unread", [
    ("embed", BGE, "numpy", []), ("stt", "any-stt", "onnx_asr", ["model"]), ("tts", "any-voice", "numpy", ["model"])])
def test_each_kind_says_whether_its_engine_and_the_memory_are_here(machine, kind, model, module, unread):
    # Kill: drop the ``absent`` branch in ``answer_readiness`` -> the first answer reads supported, red.
    # Kill: compare against ``admission()`` instead of ``known_admission()`` -> the probe raises, red.
    machine(absent=[module])
    result = _ask(kind=kind, model=model, model_bytes=40 * MiB)["result"]
    assert (result["state"], result["modules"], result["not_checked"]) == ("engine_missing", [module], [*unread, "memory"])
    machine()
    result = _ask(kind=kind, model=model, model_bytes=40 * MiB)["result"]
    assert (result["state"], result["not_checked"]) == ("supported", [*unread, "memory"])
    machine(ram=4096 * MiB)
    result = _ask(kind=kind, model=model, model_bytes=40 * MiB)["result"]
    assert (result["state"], result["not_checked"]) == ("supported", unread)
    machine(ram=64 * MiB)
    result = _ask(kind=kind, model=model, model_bytes=40 * MiB)["result"]
    assert (result["state"], result["capacity_bytes"]) == ("too_large", 64 * MiB)
    assert result["required_bytes"] > 64 * MiB


def test_what_hermes_cannot_say_is_unknown_and_never_an_error(machine, monkeypatch):
    # Kill: answer an unhandled kind with ``err`` -> no ``result``, red.
    chat = _ask(kind="chat", model="any.gguf")["result"]
    assert (chat["state"], chat["reason"], chat["not_checked"]) == ("unknown", "kind_not_answered",
                                                                    ["model", "engine", "memory"])
    other = _ask(kind="embed", model="another-model")["result"]
    assert (other["state"], other["models"]) == ("model_unknown", [BGE])

    def half_installed(name, *_args):
        raise ValueError(f"{name}.__spec__ is None")

    monkeypatch.setattr(importlib.util, "find_spec", half_installed)
    broken = _ask(kind="embed", model=BGE)["result"]
    assert (broken["state"], broken["reason"]) == ("unknown", "engine_unreadable")


@pytest.mark.parametrize("params, reason", [
    ({"kind": "embed", "model": [BGE]}, "model_invalid"), ({"kind": "tts"}, "model_invalid"),
    ({"kind": "embed", "model": BGE, "model_bytes": -1}, "model_bytes_invalid")])
def test_a_malformed_ask_is_refused(machine, params, reason):
    frame = _ask(**params)
    assert (frame["error"]["code"], frame["error"]["data"]["reason"]) == (-32602, reason)


def test_a_model_that_failed_to_load_reads_unknown_until_it_loads(machine, tmp_path):
    # Kill: drop the ``_load_errors`` write in ``_load`` -> supported, red.
    machine(ram=4096 * MiB)
    folder = tmp_path / BGE
    folder.mkdir()
    for name in ("model_quantized.onnx", "vocab.txt"):
        (folder / name).write_bytes(b"x")
    broken = [True]

    class Runner:
        def embed(self, texts):
            return [[1.0] + [0.0] * 383 for _ in texts]

    def loader(_spec, _folder):
        if broken:
            raise OSError("bad onnx")
        return Runner()

    inference.set_service(inference.LocalInferenceService(loader=loader))
    embed = {"jsonrpc": "2.0", "id": 2, "method": "runtime.embed.texts",
             "params": {"model": BGE, "models_dir": str(tmp_path), "texts": ["a"]}}
    assert "error" in handle_request(embed)
    failed = _ask(kind="embed", model=BGE)["result"]
    assert (failed["state"], failed["reason"], failed["error_class"]) == ("unknown", "load_failed", "OSError")
    broken.clear()
    assert "result" in handle_request(embed)
    assert _ask(kind="embed", model=BGE)["result"]["state"] == "supported"


def test_speech_status_names_a_missing_engine_before_a_missing_folder(machine, tmp_path):
    # Kill: move either engine check in ``inspection`` back below the folder checks -> model_missing, red.
    params = {"models_dir": str(tmp_path), "stt_model": "a-model", "tts_voice": "a-voice"}
    service = SpeechService(engines=SpeechEngines(), authority=ModelAdmission({"ram": MiB}),
                            configured=lambda: (None, None))
    try:
        machine(absent=["onnxruntime"])
        status = service.status(params)
        assert (status["stt"]["reason"], status["tts"]["reason"]) == ("engine_missing", "engine_missing")
        # Speech that is off stays off, whatever engine is here.
        assert service.status({})["stt"]["reason"] == "model_unset"
        machine()
        status = service.status(params)
        assert (status["stt"]["reason"], status["tts"]["reason"]) == ("model_missing", "model_missing")
    finally:
        service.close()
