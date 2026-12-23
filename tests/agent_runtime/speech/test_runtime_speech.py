"""``runtime.speech.*`` and ``runtime.admission.*`` — the bundled speech service and the one
model-memory admission authority (embedded-hermes D3 items 1-2).

Engines are fakes (the CI venv has neither onnx-asr nor onnxruntime) EXCEPT in the
unavailable tests, which run the real ``SpeechEngines`` with the network and every
subprocess blocked: a missing or partial model must be answered before any loader or
downloader runs. Every check names its killing mutation; the reds are recorded in the
commit that added this file.
"""

from __future__ import annotations

import base64
import json
import socket
import struct
import subprocess
import threading
import time
from dataclasses import replace
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest

import agent_runtime.speech.phonemize as speech_phonemize
from agent_runtime.speech import SpeechEngines, SpeechService
from agent_runtime.speech.contract import OUT_CHUNK_BYTES
from agent_runtime.local_llm import model_admission
from agent_runtime.local_llm.model_admission import AdmissionRefused, ModelAdmission
from agent_runtime.serve_methods import RpcContext, handle_request
from tests.agent_runtime.engine_packs import engines  # noqa: F401  (fixture)

MiB = 1 << 20
#: The Whisper engine's measured estimate (``speech.stt_engines.STT_ENGINES``), restated here so
#: a change to it is a visible edit.
WHISPER_DISK_FACTOR, WHISPER_OVERHEAD_MIB = 3.5, 240


# ── fixtures ────────────────────────────────────────────────────────────────


WHISPER_SET = ("config.json", "vocab.json", "added_tokens.json", "encoder_model_int8.onnx",
               "decoder_model_merged_int8.onnx")


def _whisper_dir(root, *, drop=(), model_type="whisper"):
    """A Whisper ONNX export in the Launcher's layout (flat), onnx-asr's ``whisper`` type."""
    folder = root / "whisper-tiny.en-int8"
    folder.mkdir()
    for name in WHISPER_SET:
        if name not in drop:
            body = json.dumps({"model_type": model_type}).encode() if name == "config.json" else b"\4" * 64
            (folder / name).write_bytes(body)
    return folder


def _phonemizer(root, family, drop=()):
    """The phonemizer artifact a voice family reads, beside the voice (its bytes are never parsed here)."""
    for name in speech_phonemize.PHONEMIZER_ARTIFACTS[family]:
        if name not in drop:
            (root / name).write_bytes(b"\2" * 8)


def _piper_voice(root, *, sidecar=True, empty_onnx=False, phonemizer=True, phonemizer_drop=()):
    onnx = root / "en_US-test-low.onnx"
    onnx.write_bytes(b"" if empty_onnx else b"\1" * 64)
    if sidecar:
        (root / "en_US-test-low.onnx.json").write_text(json.dumps(
            {"audio": {"sample_rate": 16000}, "phoneme_type": "espeak", "espeak": {"voice": "en-us"}}))
    if phonemizer:
        _phonemizer(root, "piper", phonemizer_drop)
    return onnx


KOKORO_TEST_PRESETS = ("af_heart", "af_nicole", "am_michael")


def _kokoro(root, *, voices=True, phonemizer_drop=()):
    model = root / "kokoro-v1.0.onnx"
    model.write_bytes(b"\1" * 64)
    if voices:
        # An .npz: one ``<preset>.npy`` per Kokoro voice preset.
        with zipfile.ZipFile(root / "voices-v1.0.bin", "w") as archive:
            for preset in KOKORO_TEST_PRESETS:
                archive.writestr(f"{preset}.npy", b"\3" * 32)
    _phonemizer(root, "kokoro", phonemizer_drop)
    return model


#: The speech service the test's serve owns: ``Wire`` hands it to the methods as ``RpcContext.speech``.
_INSTALLED: dict = {"svc": None}


def _install(svc):
    """Make ``svc`` the serve's speech service, closing the one before it."""
    previous, _INSTALLED["svc"] = _INSTALLED["svc"], svc
    if previous is not None and previous is not svc:
        previous.close()


class FakeEngines:
    """Records loads; transcribes to a word count; synthesizes a fixed tone."""

    def __init__(self):
        self.loads = []
        self.passes = []

    def stt_importable(self, engine="whisper-onnx"):
        return True

    def tts_importable(self):
        return True

    def load_stt(self, path, *, device, compute_type):
        self.loads.append(("stt", str(path), device, compute_type))
        return object()

    def transcribe(self, model, pcm, *, final):
        self.passes.append((len(pcm), final))
        return f"{'final' if final else 'partial'} {len(pcm) // 2} samples"

    def load_tts(self, path, *, preset=None):
        self.loads.append(("tts", str(path)) if preset is None else ("tts", str(path), preset))
        return object()

    def unload_tts(self):
        pass

    def synthesize(self, voice, text):
        yield 16000, struct.pack("<h", 1000) * 20000   # 40 000 bytes -> two 32 KiB chunks
        yield 16000, struct.pack("<h", -1000) * 100


@pytest.fixture
def authority():
    value = ModelAdmission({"ram": 1 << 40})
    model_admission._admission = value
    yield value
    model_admission._admission = None


@pytest.fixture
def fakes(authority, tmp_path):
    engines = FakeEngines()
    svc = SpeechService(engines=engines, configured=lambda: (None, None))
    _install(svc)
    yield engines, tmp_path
    _install(None)


class Wire:
    """One connection: its pushed notifications, and a call helper through the real dispatcher."""

    def __init__(self, key="conn-a"):
        self.events = []
        self.context = RpcContext(connection_key=key, transport="socket", emit=self.events.append,
                                  speech=lambda: _INSTALLED["svc"])
        self._ids = iter(range(1, 10**6))

    def call(self, method, params=None):
        return handle_request({"jsonrpc": "2.0", "id": next(self._ids), "method": method,
                               "params": params or {}}, self.context)

    def result(self, method, params=None):
        frame = self.call(method, params)
        assert "error" not in frame, frame
        return frame["result"]

    def named(self, suffix):
        return [e["params"] for e in self.events if e["method"].endswith(suffix)]


def _loaded(wire, root):
    whisper, voice = _whisper_dir(root), _piper_voice(root)
    result = wire.result("runtime.speech.load", {"models_dir": str(root), "stt_model": whisper.name,
                                                  "tts_voice": voice.stem})
    assert result["results"]["stt"]["state"] == "loaded" and result["results"]["tts"]["state"] == "loaded", result
    return result


def _wait(predicate, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


# ── missing / partial -> unavailable, no network ───────────────────────────


@pytest.fixture
def no_network(monkeypatch):
    """Every socket connect, every httpx request and every child process raises; attempts are counted.

    The httpx transports are fenced too: a socket-only fence let ``agent.model_metadata_http`` fetch
    the live catalog with HTTP 200 while both socket patches were in place (2026-10-13), and the Hub
    client (``huggingface_hub``) speaks httpx.
    """
    import httpx

    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args[:1])
        raise OSError("network and subprocesses are blocked in this test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)
    return attempts


def test_the_no_network_fence_refuses_an_httpx_request_at_its_transport(no_network):
    """Positive control for the fence itself: an httpx request is refused BY THE FENCE (counted,
    its own message), not by whatever the socket layer happens to do. Mutation: drop the two httpx
    patches -> httpcore wraps the socket refusal in its own ConnectError (not an OSError)."""
    import httpx

    with pytest.raises(OSError, match="blocked in this test"):
        httpx.Client().get("http://127.0.0.1:9/")
    assert len(no_network) == 1


@pytest.fixture
def real_engines(authority, monkeypatch):
    """The real engines with the loaders counted — they must never be reached for a bad model."""
    engines = SpeechEngines()
    reached = []
    monkeypatch.setattr(engines, "stt_importable", lambda *a: True)
    monkeypatch.setattr(engines, "tts_importable", lambda: True)
    monkeypatch.setattr(engines, "load_stt", lambda *a, **k: reached.append("stt"))
    monkeypatch.setattr(engines, "load_tts", lambda *a, **k: reached.append("tts"))
    svc = SpeechService(engines=engines, configured=lambda: (None, None))
    _install(svc)
    yield reached
    _install(None)


@pytest.mark.parametrize("case, expected", [
    ("missing", ("model_missing", "model_missing")),
    ("partial", ("model_partial", "model_partial")),
    ("empty_file", ("model_partial", "model_partial")),
])
def test_a_missing_or_partial_model_reads_unavailable_with_no_network(case, expected, tmp_path, no_network,
                                                                      real_engines):
    """Mutation: drop the ``missing`` early return in ``inspect_stt`` / ``inspect_tts`` -> the
    partial rows read ``available`` and the loader is reached."""
    if case == "partial":
        _whisper_dir(tmp_path, drop=("encoder_model_int8.onnx",))
        _piper_voice(tmp_path, sidecar=False)
    elif case == "empty_file":
        _whisper_dir(tmp_path)
        (tmp_path / "whisper-tiny.en-int8" / "vocab.json").write_bytes(b"")
        _piper_voice(tmp_path, empty_onnx=True)
    params = {"models_dir": str(tmp_path), "stt_model": "whisper-tiny.en-int8", "tts_voice": "en_US-test-low"}
    wire = Wire()
    status = wire.result("runtime.speech.status", params)
    loaded = wire.result("runtime.speech.load", params)["results"]
    assert (status["stt"]["state"], status["tts"]["state"]) == ("unavailable", "unavailable")
    assert (status["stt"]["reason"], status["tts"]["reason"]) == expected
    assert (loaded["stt"]["reason"], loaded["tts"]["reason"]) == expected
    if case == "partial":
        assert status["stt"]["missing"] == ["encoder_model_int8.onnx"]
        assert status["tts"]["missing"] == ["en_US-test-low.onnx.json"]
    assert real_engines == [] and no_network == []
    assert model_admission.admission().status()["reservations"] == []


def test_the_positive_control_a_complete_model_does_reach_the_loader(tmp_path, no_network, real_engines):
    """Same bytes as the partial row with the file restored: the loader IS reached, so the
    negative rows above are about the check, not a fixture that never gets that far."""
    _whisper_dir(tmp_path)
    _piper_voice(tmp_path)
    Wire().result("runtime.speech.load", {"models_dir": str(tmp_path), "stt_model": "whisper-tiny.en-int8",
                                          "tts_voice": "en_US-test-low"})
    assert real_engines == ["stt", "tts"] and no_network == []


def test_a_model_named_but_not_a_local_path_is_never_resolved_against_a_hub(authority, no_network,
                                                                            real_engines):
    """``stt.local.model: base`` is a Hub name upstream would download. Mutation: resolve a bare
    name without ``models_dir`` as a relative path -> ``model_missing`` instead of the typed reason."""
    svc = SpeechService(engines=_INSTALLED['svc'].engines,
                                       configured=lambda: ("base", "en_US-lessac-medium"))
    _install(svc)
    status = Wire().result("runtime.speech.status")
    assert (status["stt"]["reason"], status["tts"]["reason"]) == ("model_not_local", "model_not_local")
    assert real_engines == [] and no_network == []


def test_the_piper_resolver_downloads_nothing_under_hf_hub_offline(tmp_path, monkeypatch, no_network):
    """The bundled profile's HF_HUB_OFFLINE now covers Piper's voice download (upstream seam).
    Mutation: delete the seam's two lines -> the resolver spawns ``piper.download_voices``."""
    from speech.synthesis.local import _resolve_piper_voice_path

    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    with pytest.raises(RuntimeError, match="HF_HUB_OFFLINE"):
        _resolve_piper_voice_path("en_US-lessac-medium", tmp_path)
    assert no_network == []
    monkeypatch.delenv("HF_HUB_OFFLINE")  # positive control: without the switch it DOES try to fetch
    with pytest.raises(OSError, match="blocked"):
        _resolve_piper_voice_path("en_US-lessac-medium", tmp_path)
    assert len(no_network) == 1


# ── admission ───────────────────────────────────────────────────────────────


def test_over_budget_is_refused_and_never_over_admitted():
    """Mutation: fit check ``used + bytes <= capacity`` -> ``used <= capacity`` -> the second
    reservation is admitted and the pool holds 110 of 100."""
    authority = ModelAdmission({"ram": 100})
    authority.reserve("llm:a", kind="llm", resource="ram", bytes=60)
    with pytest.raises(AdmissionRefused) as refused:
        authority.reserve("speech:stt", kind="stt", resource="vram", bytes=50)  # vram -> the one shared pool
    assert refused.value.reason == "over_budget" and refused.value.details["reserved_bytes"] == 60
    assert authority.status()["pools"]["ram"]["reserved_bytes"] == 60


def test_an_idle_evictable_model_is_evicted_and_a_busy_one_is_not():
    """Mutation: drop ``r.idle`` from the victim filter -> the busy model is evicted."""
    authority = ModelAdmission({"ram": 100})
    evicted = []
    authority.reserve("speech:tts", kind="tts", resource="ram", bytes=60,
                      evict=lambda: evicted.append("speech:tts"))
    with pytest.raises(AdmissionRefused):  # not marked idle yet: in use
        authority.reserve("llm:a", kind="llm", resource="ram", bytes=50)
    assert evicted == []
    authority.mark("speech:tts", idle=True)
    authority.reserve("llm:a", kind="llm", resource="ram", bytes=50)
    assert evicted == ["speech:tts"]
    assert [r["holder"] for r in authority.status()["reservations"]] == ["llm:a"]


def test_a_failed_eviction_keeps_its_bytes_counted():
    """Mutation: delete the victim's row even when its evictor raised -> the LLM is admitted
    while the speech model is still resident."""
    authority = ModelAdmission({"ram": 100})

    def refuse():
        raise RuntimeError("in use")

    authority.reserve("speech:stt", kind="stt", resource="ram", bytes=60, evict=refuse)
    authority.mark("speech:stt", idle=True)
    with pytest.raises(AdmissionRefused):
        authority.reserve("llm:a", kind="llm", resource="ram", bytes=50)
    assert authority.status()["pools"]["ram"]["reserved_bytes"] == 60


def test_concurrent_reservations_never_exceed_the_pool():
    """Twenty threads race for a pool that holds ten. Mutation: take the fit check and the insert
    under separate lock acquisitions -> more than ten are admitted."""
    authority = ModelAdmission({"ram": 100})
    barrier, admitted = threading.Barrier(20), []

    def race(i):
        barrier.wait()
        try:
            authority.reserve(f"llm:{i}", kind="llm", resource="ram", bytes=10)
            admitted.append(i)
        except AdmissionRefused:
            pass

    threads = [threading.Thread(target=race, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(admitted) == 10 and authority.status()["pools"]["ram"]["reserved_bytes"] == 100


def test_a_remote_lease_lapses_unless_renewed():
    clock = {"now": 0.0}
    authority = ModelAdmission({"ram": 100}, clock=lambda: clock["now"])
    authority.reserve("remote:full", kind="llm", resource="ram", bytes=80, owner="remote", lease_seconds=10)
    clock["now"] = 9.0
    authority.reserve("remote:full", kind="llm", resource="ram", bytes=80, owner="remote", lease_seconds=10)
    clock["now"] = 18.0
    assert any(r["holder"] == "remote:full" for r in authority.status()["reservations"])
    clock["now"] = 19.5
    authority.reserve("llm:b", kind="llm", resource="ram", bytes=90)
    assert not any(r["holder"] == "remote:full" for r in authority.status()["reservations"])


def test_a_remote_holder_cannot_replace_a_local_reservation(authority):
    """A wire caller naming ``speech:stt`` gets its own ``remote:`` row. Mutation: drop the
    ``remote:`` prefix in ``runtime.admission.reserve`` -> the local row is overwritten."""
    authority.reserve("speech:stt", kind="stt", resource="ram", bytes=100)
    Wire().result("runtime.admission.reserve", {"holder": "speech:stt", "kind": "llm", "resource": "ram",
                                                "bytes": 5})
    holders = {r["holder"]: r for r in Wire().result("runtime.admission.status")["reservations"]}
    assert holders["speech:stt"]["bytes"] == 100 and holders["speech:stt"]["owner"] == "local"
    assert holders["remote:speech:stt"]["bytes"] == 5


def test_a_speech_load_is_admitted_through_the_same_authority(tmp_path):
    """Speech and LLM share one budget: with an LLM holding the pool, the voice load is refused
    and nothing is loaded. Mutation: skip ``reserve`` in ``_load_slot`` -> the voice loads."""
    authority = ModelAdmission({"ram": 200 * MiB})
    model_admission._admission = authority
    engines = FakeEngines()
    _install(SpeechService(engines=engines, configured=lambda: (None, None)))
    try:
        authority.reserve("llm:a", kind="llm", resource="ram", bytes=150 * MiB)
        voice = _piper_voice(tmp_path)
        result = Wire().result("runtime.speech.load", {"which": "tts", "tts_voice": str(voice)})
        assert result["results"]["tts"]["state"] == "refused"
        assert result["results"]["tts"]["reason"] == "over_budget"
        assert engines.loads == [] and result["tts"]["state"] == "available"
    finally:
        _install(None)
        model_admission._admission = None


def test_an_idle_speech_model_is_evicted_for_an_llm_and_a_recognizing_one_is_not(tmp_path):
    authority = ModelAdmission({"ram": 400 * MiB})
    model_admission._admission = authority
    _install(SpeechService(engines=FakeEngines(), configured=lambda: (None, None)))
    try:
        wire = Wire()
        _loaded(wire, tmp_path)
        stream = wire.result("runtime.speech.recognize.begin")["stream_id"]
        with pytest.raises(AdmissionRefused):
            authority.reserve("llm:a", kind="llm", resource="ram", bytes=320 * MiB)
        wire.result("runtime.speech.recognize.cancel", {"stream_id": stream})
        authority.reserve("llm:a", kind="llm", resource="ram", bytes=320 * MiB)
        status = wire.result("runtime.speech.status")
        assert status["stt"]["unloaded_reason"] == "evicted"
        assert sum(r["bytes"] for r in status["admission"]["reservations"]) <= 400 * MiB
    finally:
        _install(None)
        model_admission._admission = None


# ── RPC round trip ──────────────────────────────────────────────────────────


def _pcm(ms):
    return struct.pack("<h", 300) * (16 * ms)


def test_recognize_streams_partials_and_a_final_over_the_method_lane(fakes):
    """Mutation: drop the partial scheduling in ``recognize_push`` -> no partial event."""
    _engines, root = fakes
    wire = Wire()
    _loaded(wire, root)
    begun = wire.result("runtime.speech.recognize.begin", {"sample_rate": 16000})
    sid = begun["stream_id"]
    assert begun["partials"] is True
    for seq in range(10):  # 1 s in 100 ms chunks
        ack = wire.result("runtime.speech.recognize.push", {"stream_id": sid, "seq": seq,
                                                            "audio": base64.b64encode(_pcm(100)).decode()})
        assert ack["seq"] == seq
    assert _wait(lambda: wire.named(".partial"))
    final = wire.result("runtime.speech.recognize.end", {"stream_id": sid})
    assert final["text"] == "final 16000 samples" or final["adopted_partial"]
    assert final["audio_ms"] == 1000
    assert _wait(lambda: wire.named(".final"))
    assert wire.named(".final")[0]["text"] == final["text"]
    assert wire.named(".partial")[0]["stream_id"] == sid
    assert wire.call("runtime.speech.recognize.push", {"stream_id": sid, "seq": 10, "audio": ""})["error"][
        "data"]["reason"] == "stream_not_found"


def test_a_stream_refuses_a_sequence_gap_another_connection_and_bad_audio(fakes):
    _engines, root = fakes
    wire, other = Wire("conn-a"), Wire("conn-b")
    _loaded(wire, root)
    sid = wire.result("runtime.speech.recognize.begin")["stream_id"]
    chunk = base64.b64encode(_pcm(100)).decode()
    gap = wire.call("runtime.speech.recognize.push", {"stream_id": sid, "seq": 1, "audio": chunk})
    assert gap["error"]["data"] == {"reason": "seq_gap", "expected": 0}
    foreign = other.call("runtime.speech.recognize.push", {"stream_id": sid, "seq": 0, "audio": chunk})
    assert foreign["error"]["data"]["reason"] == "stream_not_found"
    odd = wire.call("runtime.speech.recognize.push", {"stream_id": sid, "seq": 0,
                                                      "audio": base64.b64encode(b"\0\0\0").decode()})
    assert odd["error"]["data"]["reason"] == "audio_invalid"
    rate = wire.call("runtime.speech.recognize.begin", {"sample_rate": 44100})
    assert rate["error"]["data"]["reason"] == "audio_format_unsupported"


def test_synthesize_pushes_base64_pcm_chunks_then_replies(fakes):
    _engines, root = fakes
    wire = Wire()
    _loaded(wire, root)
    reply = wire.result("runtime.speech.synthesize", {"text": "Hello there.", "synth_id": "utterance-1"})
    chunks = wire.named(".synthesize.chunk")
    assert reply["synth_id"] == "utterance-1"
    assert {c["synth_id"] for c in chunks} == {"utterance-1"}
    assert reply["cancelled"] is False
    audio = b"".join(base64.b64decode(c["audio"]) for c in chunks)
    assert [c["seq"] for c in chunks] == list(range(reply["chunks"])) == [0, 1, 2]
    assert len(audio) == reply["bytes"] == 40200
    assert max(len(base64.b64decode(c["audio"])) for c in chunks) <= OUT_CHUNK_BYTES
    assert reply["sample_rate"] == 16000 and reply["encoding"] == "pcm_s16le"
    no_channel = handle_request({"jsonrpc": "2.0", "id": 9, "method": "runtime.speech.synthesize",
                                 "params": {"text": "x", "synth_id": "no-push"}}, RpcContext())
    assert no_channel["error"]["data"]["reason"] == "push_channel_required"


def test_synth_cancel_only_stops_its_connection_and_frees_the_worker(fakes, monkeypatch):
    """The owner cancels at chunk one; another connection cannot cancel it."""
    engines, root = fakes
    wire, other = Wire(), Wire("conn-b")
    _loaded(wire, root)
    rendered = []

    def synthesize(_voice, text):
        rendered.append((text, 1))
        yield 16000, bytes(4)
        rendered.append((text, 2))
        yield 16000, bytes(4)

    def receive(frame):
        wire.events.append(frame)
        if frame["params"]["synth_id"] == "interrupted":
            params = {"synth_id": "interrupted"}
            assert other.result("runtime.speech.synthesize.cancel", params)["cancelled"] is False
            assert wire.result("runtime.speech.synthesize.cancel", params)["cancelled"] is True

    monkeypatch.setattr(engines, "synthesize", synthesize)
    wire.context = replace(wire.context, emit=receive)
    interrupted = wire.result("runtime.speech.synthesize", {"text": "First", "synth_id": "interrupted"})
    following = wire.result("runtime.speech.synthesize", {"text": "Next", "synth_id": "next"})
    assert interrupted["cancelled"] and interrupted["chunks"] == 1
    assert not following["cancelled"] and following["chunks"] == 2
    assert rendered == [("First", 1), ("Next", 1), ("Next", 2)]


@pytest.mark.parametrize("id_fields", [
    pytest.param({}, id="missing"),
    pytest.param({"synth_id": None}, id="null"),
    pytest.param({"synth_id": ""}, id="empty"),
    pytest.param({"synth_id": "with space"}, id="invalid-character"),
    pytest.param({"synth_id": "a" * 65}, id="too-long"),
])
def test_synthesize_refuses_a_missing_or_invalid_id_without_streaming(fakes, id_fields):
    """Restoring the server-generated ID makes the missing-field case red."""
    _engines, root = fakes
    wire = Wire()
    _loaded(wire, root)
    reply = wire.call("runtime.speech.synthesize", {"text": "Hello there.", **id_fields})
    assert reply["error"]["code"] == -32602
    assert reply["error"]["data"]["reason"] == "synth_id_invalid"
    assert wire.named(".synthesize.chunk") == []


def test_recognize_and_synthesize_refuse_before_a_model_is_loaded(fakes):
    wire = Wire()
    assert wire.call("runtime.speech.recognize.begin")["error"]["data"]["reason"] == "model_not_loaded"
    assert wire.call("runtime.speech.synthesize.cancel")["error"]["data"]["reason"] == "synth_id_invalid"
    assert wire.call("runtime.speech.synthesize", {"text": "x", "synth_id": "x"})["error"]["data"]["reason"] == "model_not_loaded"


def test_unload_releases_the_reservations(fakes, authority):
    _engines, root = fakes
    wire = Wire()
    _loaded(wire, root)
    assert {r["holder"] for r in authority.status()["reservations"]} == {"speech:stt", "speech:tts"}
    wire.result("runtime.speech.unload")
    assert authority.status()["reservations"] == []


def test_replacing_a_voice_keeps_the_resident_voice_while_it_is_in_use(fakes, monkeypatch):
    engines, root = fakes
    wire, playing = Wire(), Wire("conn-playing")
    _loaded(wire, root)
    replacement = root / "replacement"
    replacement.mkdir()
    model = _piper_voice(replacement)
    started, release = threading.Event(), threading.Event()

    def synthesize(_voice, _text):
        started.set()
        assert release.wait(3)
        yield 16000, bytes(4)

    monkeypatch.setattr(engines, "synthesize", synthesize)
    request = {"which": "tts", "tts_voice": str(model)}
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(playing.result, "runtime.speech.synthesize", {"text": "First", "synth_id": "first"})
        try:
            assert started.wait(3)
            refused = wire.result("runtime.speech.load", request)
            assert refused["results"]["tts"] == {"state": "refused", "reason": "model_in_use"}
            assert refused["tts"]["model_path"] != str(model)
        finally:
            release.set()
        assert task.result(timeout=3)["chunks"] == 1
    assert wire.result("runtime.speech.load", request)["tts"]["model_path"] == str(model)


def test_unload_cancels_voice_work_before_releasing_its_reservation(fakes, authority, monkeypatch):
    engines, root = fakes
    wire, playing = Wire(), Wire("conn-playing")
    _loaded(wire, root)
    running, let_engine_return = threading.Event(), threading.Event()

    def synthesize(_voice, _text):
        running.set()
        assert let_engine_return.wait(3)
        yield 16000, bytes(4)

    monkeypatch.setattr(engines, "synthesize", synthesize)
    with ThreadPoolExecutor(max_workers=2) as pool:
        talk = pool.submit(playing.result, "runtime.speech.synthesize", {"text": "First", "synth_id": "first"})
        try:
            assert running.wait(3)
            unload = pool.submit(Wire("conn-unload").result, "runtime.speech.unload", {"which": "tts"})
            assert _wait(lambda: wire.result("runtime.speech.status")["tts"]["state"] == "unloading")
            assert {r["holder"] for r in authority.status()["reservations"]} == {"speech:stt", "speech:tts"}
        finally:
            let_engine_return.set()
        assert talk.result(timeout=3)["cancelled"]
        assert playing.named(".synthesize.chunk") == []
        assert unload.result(timeout=3)["stt"]["state"] == "loaded"
    assert {r["holder"] for r in authority.status()["reservations"]} == {"speech:stt"}


def test_unloading_speech_to_text_ends_its_open_streams(fakes):
    """Mutation: ``unload`` stops clearing ``_streams`` -> the stream still answers after STT unload."""
    _engines, root = fakes
    wire = Wire()
    _loaded(wire, root)
    sid = wire.result("runtime.speech.recognize.begin")["stream_id"]
    chunk = base64.b64encode(_pcm(100)).decode()
    wire.result("runtime.speech.unload", {"which": "tts"})
    # Positive control: unloading the OTHER model leaves the stream open.
    assert wire.result("runtime.speech.recognize.push", {"stream_id": sid, "seq": 0, "audio": chunk})["seq"] == 0
    wire.result("runtime.speech.unload", {"which": "stt"})
    gone = wire.call("runtime.speech.recognize.push", {"stream_id": sid, "seq": 1, "audio": chunk})
    assert gone["error"]["data"]["reason"] == "stream_not_found"


# ── the phonemizer artifact (no espeak-ng) ─────────────────────────────────


@pytest.mark.parametrize("drop", [("openphonemizer-en_us.onnx",), ("openphonemizer-en_us.json",)])
def test_a_voice_without_its_phonemizer_reads_unavailable_before_the_loader(drop, tmp_path, no_network,
                                                                            real_engines):
    """No phonemizer, no speech: typed before the loader, never a load that fails or says nothing.
    Mutation: drop the ``phonemizer_missing`` return in ``inspect_tts`` -> the voice reads available
    and the loader is reached. Positive control:
    ``test_the_positive_control_a_complete_model_does_reach_the_loader`` (the same voice, artifact whole)."""
    _piper_voice(tmp_path, phonemizer_drop=drop)
    params = {"models_dir": str(tmp_path), "tts_voice": "en_US-test-low", "which": "tts"}
    wire = Wire()
    status = wire.result("runtime.speech.status", params)["tts"]
    loaded = wire.result("runtime.speech.load", params)["results"]["tts"]
    expected = ("unavailable", "phonemizer_missing", list(drop), "piper")
    assert (status["state"], status["reason"], status["missing"], status["voice_family"]) == expected
    assert (loaded["state"], loaded["reason"], loaded["missing"], loaded["voice_family"]) == expected
    assert real_engines == [] and no_network == []


def test_kokoro_is_a_voice_with_its_voices_file_and_its_own_phonemizer(tmp_path, no_network, real_engines):
    """Kokoro has no ``.onnx.json``: its companion is ``voices-v1.0.bin`` and its phonemizer misaki's.
    Mutation: keep the ``.onnx.json`` companion for every voice -> Kokoro reads ``model_partial``."""
    folder = tmp_path / "kokoro"
    folder.mkdir()
    model = _kokoro(folder)
    status = Wire().result("runtime.speech.status", {"tts_voice": str(model)})["tts"]
    assert (status["state"], status["voice_family"], status["sample_rate"]) == ("available", "kokoro", 24000)
    Wire().result("runtime.speech.load", {"which": "tts", "tts_voice": str(model)})
    assert real_engines == ["tts"]
    Wire().result("runtime.speech.unload", {"which": "tts"})
    # A Piper artifact beside Kokoro is not Kokoro's: misaki's is what it needs.
    for name in speech_phonemize.PHONEMIZER_ARTIFACTS["kokoro"]:
        (folder / name).unlink()
    _phonemizer(folder, "piper")
    status = Wire().result("runtime.speech.status", {"tts_voice": str(model)})["tts"]
    assert (status["reason"], status["missing"]) == ("phonemizer_missing", list(
        speech_phonemize.PHONEMIZER_ARTIFACTS["kokoro"]))
    (folder / "voices-v1.0.bin").write_bytes(b"")
    status = Wire().result("runtime.speech.status", {"tts_voice": str(model)})["tts"]
    assert (status["reason"], status["missing"]) == ("model_partial", ["voices-v1.0.bin"])
    assert no_network == []


def test_the_bundled_tts_engine_is_onnxruntime_never_piper_tts(monkeypatch):
    """The pack ships no ``piper`` package: availability asks for onnxruntime + numpy only.
    Mutation: route ``tts_importable`` back through ``piper_engine_importable`` -> red here."""
    from agent_runtime.install_roots import engine_door

    there = {"onnxruntime", "numpy"}
    monkeypatch.setattr(engine_door, "there", there.__contains__)
    assert SpeechEngines().tts_importable() is True
    there.remove("onnxruntime")
    assert SpeechEngines().tts_importable() is False


def test_a_damaged_speech_engine_says_so(engines, tmp_path, monkeypatch):  # noqa: F811
    from agent_runtime.install_roots import engine_door

    site = engines.install("speech", {f"{name}.py": "" for name in ("onnxruntime", "numpy", "onnx_asr")})
    (site / "onnxruntime.py").write_text("changed", encoding="utf-8")
    monkeypatch.setenv(engine_door.ENGINE_PACKS_ENV, str(site))
    engine_door.open_door()
    voice = tmp_path / "voice.onnx"
    voice.write_bytes(b"x")
    voice.with_name("voice.onnx.json").write_text(
        '{"audio": {"sample_rate": 16000}, "phoneme_type": "text"}', encoding="utf-8")
    _install(SpeechService(engines=SpeechEngines(), configured=lambda: (None, None)))
    try:
        asked = {"tts_voice": str(voice)}
        assert Wire().result("runtime.speech.status", asked)["tts"]["state"] == "available"  # a look checks nothing
        loaded = Wire().result("runtime.speech.load", {**asked, "which": "tts"})["tts"]
        seen = Wire().result("runtime.speech.status", asked)["tts"]
    finally:
        _install(None)
    assert [(view["state"], view["reason"], view["engine_problem"]) for view in (loaded, seen)] == [
        ("unavailable", "engine_missing", "damaged")] * 2


# ── Whisper on onnx-asr (no ctranslate2, no Intel OpenMP) ──────────────────


def test_a_retired_faster_whisper_folder_is_judged_as_the_onnx_engine_and_never_loaded(tmp_path, no_network,
                                                                                    real_engines):
    """A ctranslate2 folder (``model.bin``) left from the old engine reads ``model_partial``
    naming the ONNX files, before any loader. Mutation: ``engine_for`` answers Parakeet for any
    folder -> ``missing`` names Parakeet's files."""
    folder = tmp_path / "faster-whisper-tiny.en"
    folder.mkdir()
    for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        (folder / name).write_bytes(b"{}")
    status = Wire().result("runtime.speech.status", {"stt_model": str(folder)})["stt"]
    assert (status["reason"], status["engine"]) == ("model_partial", "whisper-onnx")
    assert status["missing"] == ["vocab.json", "added_tokens.json", "encoder_model_int8.onnx",
                                 "decoder_model_merged_int8.onnx"]
    assert real_engines == [] and no_network == []


def test_a_complete_folder_of_another_model_type_is_unsupported(tmp_path, no_network, real_engines):
    """Mutation: ``unsupported_model_type`` answers only for Parakeet (as it did) -> the folder
    reads available. Positive control: the same bytes naming ``whisper`` are available."""
    other = _whisper_dir(tmp_path, model_type="wav2vec2")
    status = Wire().result("runtime.speech.status", {"stt_model": str(other)})["stt"]
    assert (status["reason"], status["model_type"]) == ("model_unsupported", "wav2vec2")
    (other / "config.json").write_text(json.dumps({"model_type": "whisper"}))
    assert Wire().result("runtime.speech.status", {"stt_model": str(other)})["stt"]["state"] == "available"
    assert real_engines == [] and no_network == []


def _fake_onnx_asr(monkeypatch, asr):
    import sys
    import types

    calls = []

    def load_model(model, path, **kwargs):
        calls.append((model, path, kwargs))
        return types.SimpleNamespace(asr=asr)

    monkeypatch.setitem(sys.modules, "onnx_asr", types.SimpleNamespace(load_model=load_model))
    return calls


def test_whisper_loads_by_model_type_from_the_local_folder_on_cpu(tmp_path, monkeypatch):
    """onnx-asr stood in: the real ``SpeechEngines`` hands it the model TYPE ``whisper`` (a Hub
    name would download) and the folder, int8, CPU. Mutation: pass ``onnx-community/whisper-tiny.en``
    -> red; load the Whisper folder through the Parakeet loader -> red."""
    calls = _fake_onnx_asr(monkeypatch, FakeWhisperAsr(["hello"]))
    folder = _whisper_dir(tmp_path)
    model = SpeechEngines().load_stt(folder, device="cpu", compute_type="int8")
    assert model.engine == "whisper-onnx"
    assert calls == [("whisper", str(folder), {"quantization": "int8", "providers": ["CPUExecutionProvider"]})]


class FakeWhisperAsr:
    """onnx-asr 0.12.0's ``WhisperHf`` surface the decoder reads: token tables, config, and the
    encode / state / decoder-step / detokenize methods. Each decode step emits the next scripted
    word's token, then ``<|endoftext|>``; the start position scores ``no_speech``."""

    TOKENS = {"<|startoftranscript|>": 50257, "<|en|>": 50258, "<|transcribe|>": 50358,
              "<|nocaptions|>": 50361, "<|notimestamps|>": 50362, "<|endoftext|>": 50256}

    def __init__(self, words, *, vocab_size=51864, no_speech=0.01):
        self._tokens = dict(self.TOKENS)
        self.words = list(words)
        self.config = {"vocab_size": vocab_size}
        self.no_speech = no_speech
        self.prompts, self.encoded = [], 0

    def _encode(self, waveforms, lens):
        self.encoded += 1
        return waveforms

    def _create_state(self):
        return {"step": 0}

    def _decode(self, tokens, state, encoded):
        import numpy as np

        if state["step"] == 0:
            self.prompts.append([int(t) for t in tokens[0]])
        step = state["step"]
        vocab = 51865
        logits = np.full((1, tokens.shape[1], vocab), -30.0, dtype=np.float32)
        # the start position: no_speech against everything else
        logits[0, 0, self.TOKENS["<|nocaptions|>"]] = np.log(self.no_speech)
        logits[0, 0, 0] = np.log(1 - self.no_speech)
        target = step + 1 if step < len(self.words) else self.TOKENS["<|endoftext|>"]
        logits[0, -1, target] = 0.0
        return logits, {"step": step + 1}

    def _decode_tokens(self, tokens):
        import types

        return types.SimpleNamespace(text=" " + " ".join(self.words[int(t) - 1] for t in tokens))


def _speech(ms, level=3000):
    import numpy as np

    return np.full(16 * ms, level / 32768.0, dtype=np.float32)


def test_an_english_only_whisper_is_prompted_without_language_or_task_tokens():
    """onnx-asr's own ``recognize`` writes ``<|en|><|transcribe|>`` into every prompt, which an
    English-only model was never trained on (measured: empty text). Mutation: always use the
    multilingual prompt -> red; the positive control is a multilingual model, which gets it."""
    pytest.importorskip("numpy")  # the speech pack's; the CI test venv has none
    from agent_runtime.speech.stt_engines import WhisperDecoder

    english = FakeWhisperAsr(["the", "king"])
    assert WhisperDecoder(english)(_speech(500)) == "the king"
    assert english.prompts == [[50257, 50362]]
    multilingual = FakeWhisperAsr(["the", "king"], vocab_size=51865)
    WhisperDecoder(multilingual)(_speech(500))
    assert multilingual.prompts == [[50257, 50258, 50358, 50362]]


def test_silence_is_never_decoded_and_a_caption_or_a_gated_segment_is_no_text():
    """Mutation: drop the ``SILENCE_DBFS`` check -> the silent chunk is decoded (and a real
    Whisper writes "you"); drop the caption match -> ``[BLANK_AUDIO]`` is the text; ignore
    ``keep`` -> the gated segment is text. Positive control: speech at the same length decodes."""
    pytest.importorskip("numpy")
    from agent_runtime.speech.stt_engines import WhisperDecoder

    asr = FakeWhisperAsr(["hello"])
    decoder = WhisperDecoder(asr)
    assert decoder(_speech(1000, level=150)) == "" and asr.encoded == 0  # -46.8 dBFS: silence
    assert decoder(_speech(1000, level=300)) == "hello" and asr.encoded == 1  # -40.8 dBFS: speech
    assert WhisperDecoder(FakeWhisperAsr(["[BLANK_AUDIO]"]))(_speech(300)) == ""
    seen = []
    gated = WhisperDecoder(FakeWhisperAsr(["you"], no_speech=0.9), keep=lambda seg: seen.append(seg) or False)
    assert gated(_speech(300)) == ""
    assert seen[0].text == "you" and seen[0].no_speech_prob == pytest.approx(0.9, abs=1e-3)
    assert seen[0].avg_logprob == pytest.approx(0.0, abs=1e-6)


def test_the_service_gates_whisper_with_upstreams_confidence_thresholds(tmp_path, monkeypatch):
    """The ``keep`` the service passes is upstream's gate (``no_speech_prob > 0.6`` AND
    ``avg_logprob < -1.0``). Mutation: pass ``keep=None`` from ``_load_whisper`` -> the low-confidence
    silence segment is text."""
    pytest.importorskip("numpy")
    from agent_runtime.speech.stt_engines import WhisperSegment

    _fake_onnx_asr(monkeypatch, FakeWhisperAsr(["hello"]))
    model = SpeechEngines().load_stt(_whisper_dir(tmp_path), device="cpu", compute_type="int8")
    keep = model.model.recognize.keep
    assert keep(WhisperSegment("you", 0.9, -1.5)) is False
    assert keep(WhisperSegment("you", 0.9, -0.2)) is True  # confident: upstream keeps it
    assert keep(WhisperSegment("hello", 0.1, -1.5)) is True
    assert SpeechEngines().transcribe(model, (_speech(500) * 32768).astype("int16").tobytes(),
                                                     final=True) == "hello"


# ── Parakeet TDT: the engine the model folder's files name ──────────────────


PARAKEET_SET = ("config.json", "vocab.txt", "encoder-model.int8.onnx", "decoder_joint-model.int8.onnx")


def _parakeet_dir(root, *, drop=()):
    folder = root / "parakeet-tdt-0.6b-v2-int8"
    folder.mkdir()
    for name in PARAKEET_SET:
        if name not in drop:
            body = b'{"model_type": "nemo-conformer-tdt", "features_size": 128}' if name == "config.json" else b"\3" * 64
            (folder / name).write_bytes(body)
    return folder


def test_the_model_folders_files_choose_the_engine_and_its_reservation(fakes, authority):
    """Mutation: ``engine_for`` always answers Whisper -> the Parakeet folder reads
    ``model_partial`` (no ``vocab.json``); Parakeet's estimate swapped for Whisper's -> the
    reservation is short."""
    _engines, root = fakes
    parakeet, whisper = _parakeet_dir(root), _whisper_dir(root)
    wire = Wire()
    status = wire.result("runtime.speech.status", {"stt_model": str(parakeet)})["stt"]
    assert (status["state"], status["engine"]) == ("available", "parakeet-tdt")
    loaded = wire.result("runtime.speech.load", {"which": "stt", "stt_model": str(parakeet)})
    disk = sum(f.stat().st_size for f in parakeet.iterdir())
    assert loaded["results"]["stt"]["reserved_bytes"] == disk + 256 * MiB
    assert loaded["stt"]["engine"] == "parakeet-tdt"
    # Positive control: the whisper folder, through the same service, reads the other engine.
    swapped = wire.result("runtime.speech.load", {"which": "stt", "stt_model": str(whisper)})
    assert swapped["stt"]["engine"] == "whisper-onnx"
    assert swapped["results"]["stt"]["reserved_bytes"] == (
        int(sum(f.stat().st_size for f in whisper.iterdir()) * WHISPER_DISK_FACTOR) + WHISPER_OVERHEAD_MIB * MiB)


@pytest.mark.parametrize("drop", ["encoder-model.int8.onnx", "config.json"])
def test_a_partial_parakeet_folder_reads_unavailable_with_no_network(drop, tmp_path, no_network, real_engines):
    """A torn Parakeet download is judged against Parakeet's list, before any loader. Mutation:
    drop ``encoder-model*.onnx`` from ``engine_for``'s markers -> the config-less folder is judged
    as Whisper (``missing`` names ``vocab.json``). The positive control is the complete folder."""
    _parakeet_dir(tmp_path, drop=(drop,))
    params = {"models_dir": str(tmp_path), "stt_model": "parakeet-tdt-0.6b-v2-int8", "which": "stt"}
    status = Wire().result("runtime.speech.status", params)["stt"]
    loaded = Wire().result("runtime.speech.load", params)["results"]["stt"]
    assert (status["reason"], status["engine"], status["missing"]) == ("model_partial", "parakeet-tdt", [drop])
    assert loaded["reason"] == "model_partial"
    assert real_engines == [] and no_network == []
    (tmp_path / "parakeet-tdt-0.6b-v2-int8" / drop).write_bytes(
        b'{"model_type": "nemo-conformer-tdt"}' if drop == "config.json" else b"\3")
    Wire().result("runtime.speech.load", params)
    assert real_engines == ["stt"] and no_network == []


def test_parakeet_loads_by_model_type_from_the_local_folder_on_cpu(tmp_path, monkeypatch):
    """onnx-asr stood in: the real ``SpeechEngines`` hands it the model TYPE (never a Hub name,
    which its resolver would download) and the folder, int8, CPU. Mutation: pass
    ``nemo-parakeet-tdt-0.6b-v2`` -> red."""
    import sys
    import types

    calls, heard = [], []

    class Model:
        def recognize(self, audio, sample_rate):
            heard.append((len(audio), sample_rate))
            return " hello "

    def load_model(model, path, **kwargs):
        calls.append((model, path, kwargs))
        return Model()

    monkeypatch.setitem(sys.modules, "onnx_asr", types.SimpleNamespace(load_model=load_model))
    folder = _parakeet_dir(tmp_path)
    engines = SpeechEngines()
    model = engines.load_stt(folder, device="cpu", compute_type="int8")
    assert calls == [("nemo-conformer-tdt", str(folder),
                      {"quantization": "int8", "providers": ["CPUExecutionProvider"]})]
    pytest.importorskip("numpy")  # the speech pack's; the CI test venv has none
    assert engines.transcribe(model, _pcm(500), final=False) == "hello"
    assert heard == [(8000, 16000)]


def _speech_with_gaps(seconds):
    """Loud 16 kHz samples with a 300 ms silence every 1.3 s: an inter-word gap to cut in."""
    import numpy as np

    # Never periodic: two chunks with equal bytes would share one cache entry.
    samples = (8000 + np.arange(seconds * 16000) // 16000).astype(np.int16)
    for start in range(10400, len(samples), 20800):
        samples[start:start + 4800] = 0
    return samples


def test_a_growing_take_is_decoded_chunk_by_chunk_and_each_chunk_once():
    """Both engines (Whisper's window is 30 s, so a longer take must be cut). Mutation:
    ``chunk_cuts`` returns no cut -> one 35 s pass (the memory the chunking bounds); skip the
    cache lookup in ``_chunk_text`` -> the second pass re-decodes the finished chunks (the second
    pass decodes four chunks, not two)."""
    pytest.importorskip("numpy")  # the speech pack's; the CI test venv has none
    from agent_runtime.speech.stt_engines import CHUNK_SECONDS, ChunkedRunner, chunk_cuts

    lengths = []

    def recognize(audio):
        lengths.append(len(audio))
        return f"w{len(lengths)}"

    samples = _speech_with_gaps(35)
    runner = ChunkedRunner(recognize)
    runner.transcribe(samples[:30 * 16000].tobytes())
    first_pass = list(lengths)
    assert len(first_pass) >= 3 and max(first_pass) < CHUNK_SECONDS * 16000
    cuts = chunk_cuts(samples)
    assert cuts[:len(first_pass) - 1] == chunk_cuts(samples[:30 * 16000])  # cuts never move
    assert all(samples[cut] == 0 for cut in cuts)  # every cut lands in a gap
    lengths.clear()
    text = runner.transcribe(samples.tobytes())
    # Only the chunk the new audio closed and the open tail; the finished chunks come from cache.
    assert lengths == [cuts[-1] - cuts[-2], len(samples) - cuts[-1]]
    assert text.split()[:len(first_pass) - 1] == [f"w{i}" for i in range(1, len(first_pass))]


# ── Kokoro voice presets (owner ruling 2026-09-29: a separate ``tts_preset``) ─────


def _kokoro_folder(tmp_path):
    folder = tmp_path / "kokoro"
    folder.mkdir()
    return _kokoro(folder)


def test_status_lists_the_kokoro_presets_and_the_one_a_load_would_use(fakes):
    """Mutation: drop ``"presets": presets`` from ``inspect_tts``'s available view -> red here."""
    _engines, tmp_path = fakes
    model = _kokoro_folder(tmp_path)
    tts = Wire().result("runtime.speech.status", {"tts_voice": str(model)})["tts"]
    assert (tts["presets"], tts["preset"]) == (list(KOKORO_TEST_PRESETS), "af_heart")
    # Positive control: a Piper voice has no presets.
    piper = Wire().result("runtime.speech.status", {"tts_voice": str(_piper_voice(tmp_path))})["tts"]
    assert (piper["state"], piper["presets"], piper["preset"]) == ("available", [], None)


def test_tts_preset_reaches_the_loader_and_a_new_preset_reloads(fakes):
    """Mutation: pass no ``preset`` to ``engines.load_tts`` -> the loader sees none and red here."""
    engines, tmp_path = fakes
    model = _kokoro_folder(tmp_path)
    wire = Wire()
    params = {"which": "tts", "tts_voice": str(model), "tts_preset": "am_michael"}
    loaded = wire.result("runtime.speech.load", params)
    assert loaded["results"]["tts"]["state"] == "loaded"
    assert (loaded["tts"]["preset"], loaded["tts"]["presets"]) == ("am_michael", list(KOKORO_TEST_PRESETS))
    assert engines.loads == [("tts", str(model), "am_michael")]
    wire.result("runtime.speech.load", params)  # same preset: no reload
    wire.result("runtime.speech.load", {**params, "tts_preset": None})  # omitted: keeps the loaded one
    assert len(engines.loads) == 1
    wire.result("runtime.speech.load", {**params, "tts_preset": "af_nicole"})
    assert engines.loads[-1] == ("tts", str(model), "af_nicole")
    assert wire.result("runtime.speech.status")["tts"]["preset"] == "af_nicole"


def test_an_unknown_preset_is_typed_and_never_reaches_the_loader(fakes):
    engines, tmp_path = fakes
    model = _kokoro_folder(tmp_path)
    result = Wire().result("runtime.speech.load", {"which": "tts", "tts_voice": str(model), "tts_preset": "zz_none"})
    tts = result["results"]["tts"]
    assert (tts["state"], tts["reason"], tts["presets"]) == ("unavailable", "preset_unknown", list(KOKORO_TEST_PRESETS))
    assert engines.loads == []


def test_a_preset_on_a_piper_voice_is_unsupported(fakes):
    engines, tmp_path = fakes
    voice = _piper_voice(tmp_path)
    tts = Wire().result("runtime.speech.load", {"which": "tts", "tts_voice": str(voice),
                                                "tts_preset": "am_michael"})["results"]["tts"]
    assert (tts["state"], tts["reason"]) == ("unavailable", "preset_unsupported")
    assert engines.loads == []


@pytest.mark.parametrize("bad", [5, "", "a\0b"])
def test_a_malformed_tts_preset_is_invalid_params(fakes, bad):
    _engines, tmp_path = fakes
    frame = Wire().call("runtime.speech.load", {"which": "tts", "tts_voice": str(_kokoro_folder(tmp_path)),
                                                "tts_preset": bad})
    assert frame["error"]["data"]["reason"] == "tts_preset_invalid"


def test_load_voice_hands_the_preset_to_kokoro(tmp_path, monkeypatch):
    import agent_runtime.speech.onnx_voice as speech_onnx_voice

    model = _kokoro_folder(tmp_path)
    monkeypatch.setattr(speech_onnx_voice, "KokoroVoice", lambda voice, preset: ("kokoro", preset))
    assert speech_onnx_voice.load_voice(model, preset="am_michael") == ("kokoro", "am_michael")
    assert speech_onnx_voice.load_voice(model) == ("kokoro", speech_onnx_voice.KOKORO_DEFAULT_PRESET)
