"""An engine pack is held from a process's start, and imported only when it is, file for file, what this Hermes shipped."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.install_roots import engine_door
from tests.agent_runtime._no_window import no_window
from tests.agent_runtime.engine_packs import alone, can_be_changed, engines  # noqa: F401  (fixture)

pytestmark = pytest.mark.timeout(30)


def _hand_in(monkeypatch, *sites: Path) -> None:
    monkeypatch.setenv(engine_door.ENGINE_PACKS_ENV, os.pathsep.join(map(str, sites)))
    engine_door.open_door()


@pytest.mark.parametrize("what, word", [
    ("as shipped", None),
    ("a changed file", "damaged"),
    ("a file too many", "damaged"),
    ("a file too few", "damaged"),
    ("a link for a file", "damaged"),
    ("another build's catalog", "unverified"),
    ("no catalog", "unverified"),
    ("no lock file", "unverified"),
])
def test_a_pack_is_left_out_when(engines, monkeypatch, what, word):  # noqa: F811
    site = engines.install("speech", {"w_engine.py": "ANSWER = 42\n", "w_more/data.bin": b"1234"})
    if what == "a changed file":
        (site / "w_more" / "data.bin").write_bytes(b"1235")
    elif what == "a file too many":
        (site.parent / "note.txt").touch()
    elif what == "a file too few":
        (site / "w_more" / "data.bin").unlink()
    elif what == "a link for a file":
        if os.name == "nt":
            pytest.skip("a link needs a right there")
        (site / "w_engine.py").rename(engines.root / "w_engine.py")
        (site / "w_engine.py").symlink_to(engines.root / "w_engine.py")
    elif what == "another build's catalog":
        engines.catalog["hermes_commit"] = "0" * 40
        engines.ship()
    elif what == "no catalog":
        (engines.root / "engine-packs.json").unlink()
    elif what == "no lock file":
        os.unlink(engine_door.lock_path(str(site.parent)))
    _hand_in(monkeypatch, site)
    if word is None:
        assert importlib.import_module("w_engine").ANSWER == 42 and engine_door.problems() == {}
        assert not can_be_changed(site)
        return
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("w_engine")
    assert engine_door.problems() == {"speech": word} and str(site) not in sys.path
    assert what == "no lock file" or can_be_changed(site)  # nothing of it was loaded: it can be repaired


def test_an_engine_that_is_being_changed_is_left_out_and_asked_again(engines, monkeypatch):  # noqa: F811
    site = engines.install("speech", {"w_engine.py": "ANSWER = 42\n"})
    answer, other = alone(site)
    assert answer == "alone"
    _hand_in(monkeypatch, site)
    # MUTATION: count it as held and this import runs an engine that is being changed.
    assert (engine_door.problems(), engine_door.there("w_engine")) == ({"speech": "held"}, False)
    assert engine_door.refusal("w_engine") == (
        "held", "The speech engine is being changed right now. Try again in a moment.")
    other.communicate("")
    assert engine_door.there("w_engine") and importlib.import_module("w_engine").ANSWER == 42


def test_a_list_never_starts_a_check(engines, monkeypatch):  # noqa: F811
    site = engines.install("provider-vertex", {"w_shared/auth.py": "", "w_shared/__init__.py": ""})
    (site / "w_shared" / "auth.py").write_text("changed", encoding="utf-8")
    _hand_in(monkeypatch, site)
    assert engine_door.there("w_shared.auth") and engine_door.holder_of("w_shared.other") is None
    assert engine_door.problems() == {} and str(site) not in sys.path
    assert engine_door.refusal("w_shared.auth")[0] == "damaged"
    assert not engine_door.there("w_shared.auth")


def test_a_pack_runs_on_its_own_checked_bytecode(engines, monkeypatch, tmp_path):  # noqa: F811
    """A sealed app gives Python a bytecode cache outside the packs (``pycache_prefix``), which nothing checks."""
    def bytecode(said: str) -> bytes:
        import py_compile

        (tmp_path / "m.py").write_text(said, encoding="utf-8")
        return Path(py_compile.compile(str(tmp_path / "m.py"), cfile=str(tmp_path / "m.pyc"), dfile="site-packages/w_engine.py",
                                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)).read_bytes()

    site = engines.install("speech", {
        "w_engine.py": "def f():\n    return 'source'\n",
        f"__pycache__/w_engine.{sys.implementation.cache_tag}.pyc": bytecode("def f():\n    return 'pack'\n")})
    monkeypatch.setattr(sys, "pycache_prefix", str(tmp_path / "cache"))
    outside = Path(importlib.util.cache_from_source(str(site / "w_engine.py")))
    outside.parent.mkdir(parents=True)
    outside.write_bytes(bytecode("def f():\n    return 'outside'\n"))
    _hand_in(monkeypatch, site)
    module = importlib.import_module("w_engine")
    assert (module.f(), module.f.__code__.co_filename) == ("pack", str(site / "w_engine.py"))


def _python_starts(engines, *sites: Path, app: Path) -> subprocess.Popen:  # noqa: F811
    """A Python of the bundle: its two ``.pth`` files, no other code of ours."""
    from scripts.bundles.bundle_files import ENGINE_PACKS_PTH, ENGINE_PACKS_PTH_LINE

    core = engines.root / "python"
    core.mkdir()
    (core / "hermes-agent.pth").write_text(f"{app}\n", encoding="utf-8")
    (core / ENGINE_PACKS_PTH).write_text(ENGINE_PACKS_PTH_LINE, encoding="utf-8")
    # Twice, as ``pm.environments.activate_dependencies`` does. MUTATION: load the door again and there are two of them.
    code = (f"import site, sys; site.addsitedir({str(core)!r}); site.addsitedir({str(core)!r}); "
            "print([f.__module__ for f in sys.meta_path if f.__module__.startswith('agent_runtime')], "
            "[m for m in sys.modules if m.startswith('agent_runtime')], [p for p in sys.path if 'engines' in p], flush=True); "
            "sys.stdin.read()")
    return subprocess.Popen(
        [sys.executable, "-I", "-S", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, creationflags=no_window(),
        env={**os.environ, engine_door.ENGINE_PACKS_ENV: os.pathsep.join(map(str, sites))})


def test_a_started_process_holds_each_engine_it_was_handed(engines):  # noqa: F811
    sites = [engines.install(name, {f"w_{at}.py": ""}) for at, name in enumerate(("speech", "provider-vertex"))]
    process = _python_starts(engines, engines.root / "gone" / "site-packages", *sites,
                             app=Path(__file__).resolve().parents[2])
    # Its door and nothing else of ours; no engine on the path yet.
    assert process.stdout.readline().strip() == f"{['agent_runtime.install_roots.engine_door']} " * 2 + "[]"
    assert [can_be_changed(site) for site in sites] == [False, False]
    process.kill()
    assert process.communicate()[1] == ""
    assert [can_be_changed(site) for site in sites] == [True, True]


def test_an_error_in_the_door_never_stops_python(engines, tmp_path):  # noqa: F811
    broken = tmp_path / "app" / "agent_runtime" / "providers"
    broken.mkdir(parents=True)
    (broken / "engine_door.py").write_text("raise RuntimeError('broken')\n", encoding="utf-8")
    process = _python_starts(engines, engines.install("speech", {"w_engine.py": ""}), app=tmp_path / "app")
    # MUTATION: let the line raise and Python prints it into every program's errors.
    assert process.communicate("") == ("[] [] []\n", "") and process.returncode == 0


def test_a_subscriber_hears_once_that_an_engine_was_left_out(engines, monkeypatch):  # noqa: F811
    """At its first use, whichever process found it; and once more when Eternia has let go of one."""
    import threading

    from agent_runtime.serve.socket import list_changes
    from agent_runtime.store import event_rotation

    monkeypatch.setattr(engine_door, "listeners", [])
    list_changes.tell_engine_changes()
    published, start = [], event_rotation.log_end_offset()
    bedrock = engines.install("provider-bedrock", {"boto3/__init__.py": ""})
    speech = engines.install("speech", {"piper.py": ""})
    (bedrock / "boto3" / "__init__.py").write_text("changed", encoding="utf-8")
    _alone, eternia = alone(speech)
    _hand_in(monkeypatch, bedrock, speech)
    for _ in range(2):
        assert (engine_door.check("provider-bedrock"), engine_door.check("speech")) == ("damaged", "held")
    eternia.communicate("")
    assert engine_door.there("piper") and engine_door.check("speech") is None
    monkeypatch.setattr(list_changes, "publish_list_change", lambda kind, facts, **kw: published.append((kind, facts)))
    monkeypatch.setattr(list_changes.LIST_SUBSCRIPTIONS, "has_subscribers", lambda: False)
    monkeypatch.setattr(list_changes, "_follower", threading.Thread())
    list_changes._follow(start)
    assert published == [("engines", {})] * 2


def _speech(monkeypatch, fails):
    from agent_runtime.speech import SpeechEngines

    def sounds(_text):
        if fails:
            raise RuntimeError("no such voice")
        yield 16000, b"\0\0"

    list(SpeechEngines().synthesize(SimpleNamespace(synthesize=sounds), "hello"))


def _take(monkeypatch, fails):
    from agent_runtime.speech import SpeechEngines

    def transcribe(_pcm):
        if fails:
            raise RuntimeError("no such model")
        return ""  # silence is a result

    SpeechEngines().transcribe(SimpleNamespace(model=SimpleNamespace(transcribe=transcribe)), b"", final=True)


def _vertex(monkeypatch, fails):
    from agent import vertex_adapter

    monkeypatch.setattr(vertex_adapter, "_ensure_google_auth", lambda: True)
    monkeypatch.setattr(vertex_adapter, "_needs_refresh", lambda creds: False)
    monkeypatch.setattr(vertex_adapter, "_cached_credentials",
                        lambda *_: (SimpleNamespace(token=None if fails else "t"), "project"))
    vertex_adapter.get_vertex_credentials()


def _azure(monkeypatch, fails):
    from agent import azure_identity_adapter

    def mint():
        if fails:
            raise RuntimeError("signed out")
        return "t"

    monkeypatch.setattr(azure_identity_adapter, "build_credential", lambda config: None)
    monkeypatch.setattr(azure_identity_adapter, "_require_azure_identity",
                        lambda: SimpleNamespace(get_bearer_token_provider=lambda *_: mint))
    azure_identity_adapter.build_token_provider()()


def _aws_keys(monkeypatch):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "made-up")
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)


def _converse(monkeypatch, fails):
    from io import BytesIO

    import boto3
    from botocore.awsrequest import AWSResponse

    from agent import bedrock_adapter

    class Body(BytesIO):
        def stream(self, *_args, **_kwargs):
            yield self.read()

    said = b'{"output": {"message": {"role": "assistant", "content": [{"text": "hi"}]}}, "stopReason": "end_turn"}'
    _aws_keys(monkeypatch)
    monkeypatch.setattr(bedrock_adapter, "_require_boto3", lambda: boto3)
    bedrock_adapter.reset_client_cache()
    client = bedrock_adapter._get_bedrock_runtime_client("us-east-1")
    assert client is bedrock_adapter._get_bedrock_runtime_client("us-east-1")
    client.meta.events.register("before-send", lambda request, **_: AWSResponse(
        request.url, 403 if fails else 200, {"content-type": "application/json"}, Body(b"{}" if fails else said)))
    client.converse(modelId="m", messages=[{"role": "user", "content": [{"text": "hi"}]}])


def _answering(client, fails):
    import httpx

    client._mounts, client._transport = {}, httpx.MockTransport(lambda request: httpx.Response(403 if fails else 200, json={
        "id": "m", "type": "message", "role": "assistant", "model": "m", "content": [], "stop_reason": "end_turn",
        "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}))
    return client


def _claude_on_bedrock(monkeypatch, fails):
    from agent import anthropic_adapter

    _aws_keys(monkeypatch)
    client = anthropic_adapter.build_anthropic_bedrock_client("us-east-1").with_options(max_retries=0)
    _answering(client._client, fails)
    client.messages.create(model="anthropic.m", max_tokens=1, messages=[{"role": "user", "content": "hi"}])


def _openai_on_bedrock(monkeypatch, fails):
    from agent import bedrock_adapter

    _aws_keys(monkeypatch)
    client = _answering(bedrock_adapter.build_bedrock_openai_http_client("us-east-1"), fails)
    client.post("https://bedrock-mantle.us-east-1.api.aws/openai/v1/responses", json={}).raise_for_status()


@pytest.mark.parametrize("pack, work", [
    ("speech", _speech), ("speech", _take), ("provider-vertex", _vertex), ("provider-azure-identity", _azure),
    ("provider-bedrock", _converse), ("provider-bedrock", _claude_on_bedrock), ("provider-bedrock", _openai_on_bedrock)])
def test_an_engine_ran_only_once_it_finished_real_work_here(engines, monkeypatch, pack, work):  # noqa: F811
    """Eternia removes the older copy on this word, so what is held, checked, imported or refused must not say it.

    MUTATION: say it before the result, for a refusal, of a pack that is not on the path, or each time: each reddens."""
    from agent_runtime.providers import tell_engine_changes

    told = []
    monkeypatch.setattr(engine_door, "listeners", [])
    for _ in range(2):  # as each process that serves chats does as it starts, once for each agent
        tell_engine_changes()
    engine_door.listeners.clear()
    site = engines.install(pack, {"w_engine.py": ""})
    _hand_in(monkeypatch, site)
    work(monkeypatch, fails=False)
    assert engine_door.ran() == {}, "this process does not import from it"
    importlib.import_module("w_engine")
    engine_door.listeners.append(lambda: told.append(engine_door.ran()))
    with suppress(Exception):
        work(monkeypatch, fails=True)
    assert engine_door.ran() == {} and told == []
    for _ in range(2):
        work(monkeypatch, fails=False)
    assert engine_door.ran() == {pack: str(site)} and told == [{pack: str(site)}]
