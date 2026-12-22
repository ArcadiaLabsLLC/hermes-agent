"""The phone entry end to end: the embedded serve over the in-memory transport, a fake host store.

Embedded-hermes plan Stage 2 exit, as amended by the owner ruling of 2026-09-30 ("no secret is on
disk in plaintext; the chat history is upstream's files under the OS's file protection"), proven
through the entry the phone shim calls rather than through each seam on its own. One app folder, the ``bundled-phone`` profile's config, a fake host secure
store bound over the folder; then, over ``EmbeddedServe`` frames only:

1. ``runtime.provider.signin.*`` signs in a fake provider — the in-process runner
   (every profile's, since RT-PROVIDER-SIGN-IN-RUNS-INSIDE-THE-RUNNING-HERMES) runs the provider's driver, which saves the key
   through Hermes's own ``.env`` writer (the host-store seam);
2. ``runtime.chat.message`` runs one chat turn — the in-process engine (the one every chat with an
   agent runs on, RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT) and the SDK-free client
   (``agent.provider_sdks: false``) against a loopback provider, which must receive the key;
3. a byte scan of the whole app folder finds no key, and the host was asked to protect the
   Hermes home (``protect_history_dir``) before the serve ran.

POSITIVE CONTROLS: the key reached the provider and sits in the host store's slots; the chat
reached the provider and the same byte scan FINDS it in the history (upstream's state DB), so
the scan looked where the bytes are. No Hermes process was started
(the gateway's git branch probe is the one named spawn left; see the assertion).

The entry's refusals: unbound, ``EmbeddedServe.start`` raises ``HostStoreNotBound`` and writes
nothing; a binding whose root does not hold the Hermes home raises ``OutsideStoreRoot``; a
binding with no ``protect_history_dir`` raises ``HistoryProtectionMissing``; the loop's lifecycle placeholders are registered before the serve thread exists.

Killing mutations (applied, red recorded, reverted — see the commit message).
"""

from __future__ import annotations

from agent_runtime.upstream_doors import transcript_rows
from persistence.conversation.sessions import SessionQuery, SessionWindow

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from agent_runtime.secret_files import binding
from agent_runtime.serve_process.in_memory import EmbeddedServe, app_folder_environment
from hermes_cli.harness_parts.chat_turn_argv import serve_harness

if __name__ == "phone_turn_scenario":
    # The child (:data:`_CHILD`): the host's secure store is the app's, not the wheel's, and the wheel
    # ships no ``tests`` package, so the CI fake is loaded by its file beside this one.
    import importlib.util as _importlib_util

    _fake_spec = _importlib_util.spec_from_file_location("host_store_fake", Path(__file__).with_name("host_store_fake.py"))
    _fake = _importlib_util.module_from_spec(_fake_spec)
    _fake_spec.loader.exec_module(_fake)
    FakeHostSecureStore = _fake.FakeHostSecureStore
else:
    from tests.agent_runtime.host_store_fake import FakeHostSecureStore

pytestmark = [pytest.mark.timeout(180), pytest.mark.e2e_child]

REPO_ROOT = Path(__file__).resolve().parents[2]

SECRET = "phone-e2e-provider-key-4c7a"
CHAT = "saffron-lighthouse-cadenza"
REPLY = "vermilion-harbour-sonnet"
NEEDLES = (SECRET, CHAT, REPLY)
KEY_ENV = "PHONE_E2E_PROVIDER_KEY"
PROVIDER = "phone-test"


class Provider(BaseHTTPRequestHandler):
    requests: list = []

    def log_message(self, *_):
        pass

    def do_GET(self):
        self._send("application/json", json.dumps({"object": "list", "data": [{"id": "test-model"}]}).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.requests.append((self.headers.get("Authorization"), body))
        if self.path.endswith("/responses"):  # the harness chat lane resolves this endpoint to the Responses wire
            done = {"id": "resp", "object": "response", "status": "completed", "model": "test-model",
                    "output": [{"type": "message", "id": "msg", "role": "assistant", "status": "completed",
                                "content": [{"type": "output_text", "text": REPLY, "annotations": []}]}],
                    "usage": {"input_tokens": 12, "output_tokens": 3, "total_tokens": 15}}
            if not body.get("stream"):
                return self._send("application/json", json.dumps(done).encode())
            events = (("response.created", {"type": "response.created",
                                            "response": {**done, "status": "in_progress", "output": []}}),
                      ("response.output_text.delta", {"type": "response.output_text.delta", "item_id": "msg",
                                                      "output_index": 0, "content_index": 0, "delta": REPLY}),
                      ("response.completed", {"type": "response.completed", "response": done}))
            return self._send("text/event-stream", "".join(f"event: {kind}\ndata: {json.dumps(event)}\n\n"
                                                           for kind, event in events).encode())
        base = {"id": "r", "object": "chat.completion.chunk", "created": 1, "model": "test-model"}
        rows = [{**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": REPLY},
                                      "finish_reason": None}]},
                {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15}}]
        self._send("text/event-stream", ("".join("data: " + json.dumps(r) + "\n\n" for r in rows)
                                         + "data: [DONE]\n\n").encode())

    def _send(self, kind, data):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Frames:
    """The host side of the in-memory pipe: every frame, and a wait for a reply by id."""

    def __init__(self) -> None:
        self.frames: list[dict] = []
        self._cond = threading.Condition()

    def on_frame(self, line: str) -> None:
        if not line:
            return
        with self._cond:
            self.frames.append(json.loads(line))
            self._cond.notify_all()

    def wait_for(self, match, timeout: float = 60.0) -> dict:
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                found = next((f for f in self.frames if match(f)), None)
                if found is not None:
                    return found
                left = deadline - time.monotonic()
                assert left > 0, f"no matching frame; last frames: {self.frames[-5:]}"
                self._cond.wait(left)


class Phone:
    def __init__(self, serve: EmbeddedServe, frames: Frames) -> None:
        self.serve, self.frames, self._n = serve, frames, 0

    def call(self, method: str, params: dict) -> dict:
        self._n += 1
        rid = f"r{self._n}"
        self.serve.send(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}))
        frame = self.frames.wait_for(lambda f: f.get("id") == rid and ("result" in f or "error" in f))
        assert "result" in frame, frame
        return frame["result"]


@pytest.fixture()
def app(tmp_path, monkeypatch):
    app_dir = tmp_path / "app"
    for name, value in app_folder_environment(app_dir).items():
        Path(value).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(name, value)
    monkeypatch.delenv(KEY_ENV, raising=False)
    binding.unbind_host_store()
    yield app_dir
    binding.unbind_host_store()


def _phone_config(home: Path, port: int) -> None:
    from agent_runtime.install_roots import apply_to_config, load_profile

    base = {"model": {"default": "test-model", "provider": f"custom:{PROVIDER}"},
            "providers": {PROVIDER: {"api": f"http://127.0.0.1:{port}/v1", "key_env": KEY_ENV}},
            "dashboard": {"turn_isolation": False}, "mcp_servers": {}}
    config = apply_to_config(load_profile("bundled-phone"), base)
    # Hermes's own YAML writer: the test environment carries Hermes's dependencies, which do not
    # include PyYAML (the file errored at import under scripts/run_tests.sh).
    from hermes_yaml import safe_dump

    (home / "config.yaml").write_text(safe_dump(config), encoding="utf-8")


def _sign_in_driver(verify, flow, expiry=None):
    """The fake provider's grant: show a device code, then save the key the way Hermes saves one."""
    from hermes_cli import config

    verify("https://provider.example/device", "PHON-E2E1")
    config.save_env_value(KEY_ENV, SECRET)


def _leaks(root: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in root.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            for needle in NEEDLES:
                if needle.encode("utf-8") in data or needle.encode("utf-16-le") in data:
                    found.setdefault(needle, []).append(path.relative_to(root).as_posix())
    return found


def _sign_in(phone: Phone) -> None:
    login = phone.call("runtime.provider.signin.begin", {"provider": PROVIDER})
    deadline = time.monotonic() + 30
    while (view := phone.call("runtime.provider.signin.poll", {"login_id": login["login_id"]}))["state"] \
            not in {"succeeded", "failed", "cancelled"}:
        assert time.monotonic() < deadline, view
        time.sleep(.05)
    assert view["state"] == "succeeded", view


def _reserved_chat_turn(phone: Phone, install_id: str) -> dict:
    """The turn a phone's chat sends: ``runtime.chat.message``, which reserves the turn (its accept
    records the serve's process identity) before a worker runs it; read to its ``exit`` frame. It is sent into
    Home's ready chat, hidden until the serve's send-accepted hook shows it."""
    asked = len(Provider.requests)
    ready = phone.call("runtime.home.next_chat.ensure", {"persona_id": "phone_agent", "client_scope": "c" * 64})
    params = {"install_id": install_id, "client_scope": "c" * 64, "turn_request_id": "phone-reserved-1",
              "persona_id": "phone_agent", "persona_instance_id": ready["persona_instance_id"],
              "session_id": ready["session_id"], "message": f"Please remember {CHAT}"}
    phone.serve.send(json.dumps({"jsonrpc": "2.0", "id": "reserved", "method": "runtime.chat.message",
                                 "params": params}))
    frame = phone.frames.wait_for(lambda f: f.get("id") == "reserved" and ("result" in f or "error" in f))
    ack = frame.get("result") or {"error": frame.get("error")}
    rid = ack.get("request_id")
    exit_frame = phone.frames.wait_for(lambda f: f.get("id") == rid and f.get("event") == "exit", 120) if rid else None
    lines = [f for f in phone.frames.frames if f.get("id") == rid and f.get("event") != "exit"]
    # Intelligence Chat's first call (RT-PHONE-DISCUSSION-SERVICE-NOT-BOUND-IN-THE-APP).
    phone.serve.send(json.dumps({"jsonrpc": "2.0", "id": "discussion", "method": "runtime.discussion.capabilities",
                                 "params": {}}))
    discussion = phone.frames.wait_for(lambda f: f.get("id") == "discussion" and ("result" in f or "error" in f))
    # The work engine's start (RT-PHONE-WORK-ENGINE-START-FAILS-ON-A-MISSING-BATCH-MODULE).
    work = [f["line"] for f in phone.frames.frames if f.get("event") == "stderr"
            and "work engine did not start" in f.get("line", "")]
    listed = phone.call("runtime.operator.conversation.list",
                        {"install_id": install_id, "client_scope": "c" * 64, "limit": 100})["conversations"]
    return {"ack": ack, "exit_code": exit_frame and exit_frame.get("code"), "lines": lines[-40:],
            "listed": ready["session_id"] in {row["session_id"] for row in listed},
            "discussion": discussion, "work_engine_failed": work, "model_requests": len(Provider.requests) - asked,
            "reply_seen": any(REPLY in json.dumps(f) for f in lines)}


def _what_the_turn_left(home: Path, store: FakeHostSecureStore) -> dict:
    """Read back the history the byte scan covers, and what the host was asked to protect."""
    from persistence_assembly import open_persistence, profile_scope

    with open_persistence(profile_scope(home=home), eager=True) as db:
        rows = db.sessions.list_sessions(SessionQuery(), SessionWindow(limit=10))
        transcript = json.dumps([transcript_rows(db, row.as_list_row()["id"]) for row in rows])
    return {
        "chat_auth": [auth for auth, body in Provider.requests if CHAT in json.dumps(body)],
        "key_in_store": any(SECRET.encode() in value for value in store.slots.values()),
        "state_db_bytes": (home / "state.db").stat().st_size if (home / "state.db").is_file() else 0,
        "transcript": [needle for needle in (CHAT, REPLY) if needle in transcript],
        "protected": list(store.protected),
        "home": str(home),
    }


def _gateway_answer(peer, method: str, params: dict) -> dict:
    """The in-process gateway's raw answer frame (``peer.call`` keeps only the error code)."""
    import uuid
    from concurrent.futures import Future

    rid, future = uuid.uuid4().hex, Future()
    with peer._lock:
        peer._pending[rid] = future
    try:
        peer.write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        return future.result(timeout=60)
    finally:
        with peer._lock:
            peer._pending.pop(rid, None)


def _absent_features(wheel: str) -> dict:
    """What the owner's phone decisions left out (2026-09-30), asked of the live in-process gateway
    after the turn: D3 the secrets vault (``vault.*``), D5 typed slash commands (``slash.exec``: the
    worker it would start is a stand-in), D4 DuckDuckGo search (``plugins.web.ddgs``)."""
    from agent.web_search_registry import list_providers
    from agent_runtime.chat_turn import operator_gateway_session

    out = {"web_providers": sorted(p.name for p in list_providers()),
           "ddgs_loaded": sorted(m for m in sys.modules if m.startswith("plugins.web.ddgs"))}
    if wheel != "phone":  # the full wheel's vault is real: listing it would open an OS keyring
        return out
    actor = next(iter(operator_gateway_session._actors.values()))
    peer, session_id = actor.peer.transport, actor.sid
    out["vault"] = {m: _gateway_answer(peer, m, {}) for m in ("vault.list", "vault.sources", "vault.lock")}
    out["slash"] = _gateway_answer(peer, "slash.exec", {"session_id": session_id, "command": "/help"})
    return out


def _store_the_phone_agent() -> None:
    """The stored agent the chat turn addresses: only a stored persona takes a turn, so the app's own
    (default) profile is given its persona row before the serve starts."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona
    from hermes_cli.harness_parts.init_commands import init_harness_store

    AgentStore().save(AgentPersona("phone_agent", "Default", "profile", hermes_profile="default"))
    init_harness_store()  # as the phone's boot does: the default workspace Home's ready chat is placed in


def phone_turn(app: Path, wheel: str = "phone") -> dict:
    """Sign in and run one chat turn over ``EmbeddedServe`` frames; report what the turn left.

    Runs in the child interpreter the test starts (:data:`_CHILD`), so the phone wheel's absent
    modules are really absent and nothing an earlier test imported is already loaded.
    """
    from agent_runtime.providers import browser_login as wire

    for name, value in app_folder_environment(app).items():
        Path(value).mkdir(parents=True, exist_ok=True)
        os.environ[name] = value
    os.environ.pop(KEY_ENV, None)
    os.environ["HERMES_HEAD_HOME"] = os.environ["HERMES_HOME"]  # as the phone's host sets it
    home = Path(os.environ["HERMES_HOME"])
    Provider.requests = []
    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    _phone_config(home, provider.server_port)
    _store_the_phone_agent()
    wire._DRIVERS[PROVIDER] = _sign_in_driver
    store = FakeHostSecureStore()
    store.bind(profile="phone-e2e", store_root=app)
    spawned: list = []
    real_popen = subprocess.Popen

    class RecordingPopen(real_popen):  # a class: asyncio's Windows loop subclasses subprocess.Popen at import
        def __init__(self, args, *rest, **kwargs):
            spawned.append(str(args))
            super().__init__(args, *rest, **kwargs)

    subprocess.Popen = RecordingPopen
    frames = Frames()
    serve = EmbeddedServe(frames.on_frame, harness=serve_harness())
    serve.start()
    phone = Phone(serve, frames)
    try:
        install_id = frames.wait_for(lambda f: f.get("event") == "ready")["install"]["install_id"]
        assert install_id
        _sign_in(phone)
        os.environ.pop(KEY_ENV, None)  # the chat must find the key through the host store, not this process
        reserved = _reserved_chat_turn(phone, install_id)
        absent = _absent_features(wheel)
    finally:
        serve.close()
        exit_code = serve.wait(60)
        provider.shutdown()
        provider.server_close()
        subprocess.Popen = real_popen
    return {"turn": "completed" if reserved["exit_code"] == 0 else reserved["exit_code"],
            "turn_tail": json.dumps(reserved["lines"])[-3000:],
            "reply": REPLY if reserved["reply_seen"] else None, "exit_code": exit_code, "spawned": spawned,
            "absent": absent, "reserved": reserved, "psutil_stand_in": _psutil_is_the_stand_in(),
            **_what_the_turn_left(home, store)}


def _psutil_is_the_stand_in() -> bool:
    from agent_runtime.phone import psutil_stand_in

    return psutil_stand_in.is_stand_in(sys.modules.get("psutil"))


#: The child. ``phone``: its only first-party tree is the phone wheel's app tree
#: (:func:`_stage_phone_wheel`) — directory scans (the tool registry, the plugin loader) see only the
#: files the wheel ships, and with no ``.git`` nothing asks ``git`` for Hermes's version. A finder on
#: top records every import of a switched-off module outside a ``find_spec`` presence probe, with the
#: line that made it — a turn that swallows the ImportError still reached into the switched-off
#: tree. ``full``: the checkout, every module installed, the version primed as a wheel's stamp.
_CHILD = r"""
import json, sys
from pathlib import Path

app, test_file, wheel, checkout = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4]).resolve()
OFF = tuple(json.loads(sys.argv[5]))
OMITTED = frozenset(json.loads(sys.argv[6]))
FORCED = frozenset(json.loads(sys.argv[7]))  # switched off, yet the profile ships it by name
root = Path.cwd().resolve()
if sys.platform == "win32":
    # CPython's platform module asks WMI for the Windows version and, when WMI times out on a busy
    # box, spawns `cmd /c ver` -- a process the `spawned == []` assertion then (rightly) sees. The
    # version is a test-host fact, not the turn's: read it without a subprocess (2 of ~11 runs).
    import platform as _platform

    def _ver_without_a_subprocess(system="", release="", version="", supported_platforms=()):
        w = sys.getwindowsversion()
        return system or "Microsoft Windows", release, f"{w.major}.{w.minor}.{w.build}"

    _platform._syscmd_ver = _ver_without_a_subprocess
if wheel == "phone":
    sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != checkout]

class _NoOmitted:
    # The phone wheel ships no psutil, pydantic, ...; the test venv has them. Every finder answers "not found",
    # as on a device: an import raises ModuleNotFoundError and find_spec reads None, so the entry
    # installs its stand-in (RT-PHONE-E2E-TURN-RUNS-WITH-THE-HOSTS-PSUTIL).
    def __init__(self, inner):
        self.inner = inner

    def find_spec(self, name, path=None, target=None):
        if name.partition(".")[0] in OMITTED:
            return None
        return self.inner.find_spec(name, path, target)

    def __getattr__(self, name):
        return getattr(self.inner, name)

if wheel == "phone":
    if "psutil" not in OMITTED or (loaded := OMITTED & set(sys.modules)):
        raise SystemExit(f"control failed: the phone child could not hide {loaded or 'psutil'}")
    sys.meta_path[:] = [_NoOmitted(f) for f in sys.meta_path]
attempts = []

def _off(name):
    return name not in FORCED and any(name == m or name.startswith(m + ".") for m in OFF)

def _importer(frame):
    probe = False
    site = None
    while frame is not None:
        code = frame.f_code
        name = code.co_filename.replace("\\", "/")
        if code.co_name == "find_spec" and name.endswith(("importlib/util.py", "importlib.util>")):
            probe = True
        if site is None and not name.startswith("<") and "/importlib/" not in name:
            site = (Path(code.co_filename).resolve(), frame.f_lineno)
        frame = frame.f_back
    return probe, site

class PhoneWheel:
    def find_spec(self, name, path=None, target=None):
        if _off(name):
            probe, site = _importer(sys._getframe(1))
            if not probe and site is not None:
                where, line = site
                rel = where.relative_to(root).as_posix() if where.is_relative_to(root) else str(where)
                attempts.append({"module": name, "site": rel, "line": line})
            raise ModuleNotFoundError(f"not in the phone wheel: {name}", name=name)

if wheel == "phone":
    sys.meta_path.insert(0, PhoneWheel())
    import hermes_cli
    if not Path(hermes_cli.__file__).resolve().is_relative_to(root):
        raise SystemExit(f"control failed: hermes_cli imported from {hermes_cli.__file__}, not the staged wheel")
    try:
        import tools.terminal_tool  # noqa: F401
        raise SystemExit("control failed: tools.terminal_tool imported")
    except ModuleNotFoundError:
        pass

scanned = []
if wheel == "phone":  # what upstream's directory scan imported (model_tools calls it at its import)
    import tools.registry as _registry

    _real_discover = _registry.discover_builtin_tools

    def _recording_discover(*args, **kwargs):
        found = _real_discover(*args, **kwargs)
        scanned.extend(found)
        return found

    _registry.discover_builtin_tools = _recording_discover

if wheel == "full":  # a checkout carries .git; the wheel's version is its stamp, never `git describe`'s
    import hermes_cli.version_info as version_info
    version_info._cached_version_info = version_info.VersionInfo("0.0.0", "0.0.0", 0, "0" * 39 + "1", None, "build")

import importlib.util
spec = importlib.util.spec_from_file_location("phone_turn_scenario", test_file)
scenario = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scenario)
result = scenario.phone_turn(app, wheel)
result["attempted"] = attempts
result["registry_loaded"] = "terminal_backends.process_registry" in sys.modules
result["scanned"] = scanned
if wheel == "phone":  # the forced tree resolves through the path the entry mounted (the recorder bypassed)
    import importlib.machinery
    import tools

    result["tools_path"] = list(tools.__path__)
    found = importlib.machinery.PathFinder.find_spec("tools.terminal_tool", tools.__path__)
    result["forced_origin"] = found.origin if found else None
print("RESULT " + json.dumps(result), flush=True)
# The turn's daemon threads (auto-title, the token writer) outlive the serve; interpreter exit with
# one of them holding the import lock hangs in SessionDB.__del__'s lazy import (a runtime-queue row).
# The scenario is over: leave without finalizing.
sys.stderr.flush()
import os
os._exit(0)
"""


def _stage_phone_wheel(dest: Path) -> tuple[str, ...]:
    """Lay out the phone wheel's app tree at *dest*: the profile gate's kept modules (the closure walk,
    their enclosing packages) with the packager's own file list (package data, resources, the build
    stamp), and beside it (``dest.parent / phone_forced``) the packager's sibling tree — the forced set's
    ``tools`` / ``plugins`` modules, which the embedded entry mounts and upstream's directory scans must
    never see. The rest of the forced set is not staged: the switched-off modules kept code imports
    unguarded are the gate's work list, and the turn must not reach them (the recorder refuses every
    switched-off name, staged or not). Returns the switched-off prefixes."""
    from agent_runtime.install_roots import load_profile
    from scripts.bundle_profile_closure import walking_for
    from tests._downstream.import_rows_memo import memoized_import_rows

    # The closure walk's per-file import rows come from a content-keyed memo shared by the clone's worktrees:
    # re-parsing ~3,300 unchanged modules was 24 s of this case's ~58 s on every push
    # (FH-PREPUSH-TOUCHED-OVER-BUDGET-ON-THE-EMBEDDED-PHONE-SESSION-FILE). An edited file is parsed again.
    with memoized_import_rows(), walking_for(load_profile("bundled-phone").packaging_targets):
        return _stage_phone_wheel_uncached(dest)


def _stage_phone_wheel_uncached(dest: Path) -> tuple[str, ...]:
    import shutil

    from agent_runtime.install_roots import FORCED_TREE_DIR
    from agent_runtime.install_roots import load_profile
    from scripts.bundle_profile_closure import profile_walk
    from scripts.bundle_profile_package import bake_dir, first_party_files, split_forced_tree
    from scripts.bundles.bundle_files import BUILD_SHA_FILE, tracked_files
    from scripts.bundles.plan import Plan, _with_parents, forced_modules, forced_tree_plan

    manifest = load_profile("bundled-phone")
    walk, index = profile_walk(manifest, parents=True)
    kept = _with_parents(set(walk.kept) | set(manifest.packaging_forced_modules), index)
    loaded = forced_modules(walk, index)
    sibling = forced_tree_plan(manifest, _with_parents(kept | loaded, index), loaded)
    plan = Plan(profile=manifest.profile, target="android_arm64", python_version="3.14",
                first_party=kept | sibling, pinned=loaded, distributions=set(), sibling=sibling)
    files = first_party_files(plan, index, tracked_files(), manifest.packaging_resources,
                              manifest.excluded_data, manifest.packaging_skill_platforms)
    app_files, tree_files = split_forced_tree(files, sibling, index)
    tree = dest.parent / FORCED_TREE_DIR
    for base, rels in ((dest, app_files), (tree, tree_files)):
        for rel in rels:
            (base / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO_ROOT / rel, base / rel)
    (dest / BUILD_SHA_FILE).write_text("0" * 39 + "1\n", encoding="utf-8")
    # The wheel ships its bytecode baked (``--bake-with``). Unbaked, every import of the turn compiles,
    # and a daemon thread still compiling at exit holds the import lock that ``SessionDB.__del__``'s
    # lazy import then waits on forever (a runtime-queue row).
    bake_dir(dest, Path(sys.executable))
    bake_dir(tree, Path(sys.executable))
    return tuple(manifest.switched_off_modules)


def _unseamed(attempts: list[dict]) -> list[dict]:
    """The attempts not made by a module-level ``try: import … except ImportError`` seam.

    A module-level guarded import is the profile's seam (the gate reads the same shape as
    "not pinned"): it binds a stand-in and the importer loads. Anything else — a lazy import
    whose ImportError the caller swallowed, an unguarded one — is the turn reaching into code
    the phone does not have.
    """
    from scripts.bundle_profile_closure import _imports

    seams = {}
    out = []
    for attempt in attempts:
        path = REPO_ROOT / attempt["site"]
        if path not in seams:
            module = attempt["site"][:-3].replace("/", ".").removesuffix(".__init__")
            seams[path] = {line for _dotted, eager, guarded, line in _imports(path, module, path.name == "__init__.py")
                           if eager and guarded} if path.is_file() else set()
        if attempt["line"] not in seams[path]:
            out.append(attempt)
    return out


def _device_env() -> dict[str, str]:
    """This process's environment with the device's ``PATH``: the interpreter's folder and the OS's.

    A phone has no command-line agents installed. The test host may: an operator's ``copilot`` on
    ``PATH`` (VS Code's copilot-shim on the Windows box, RT-WINDOWS-BASELINE-REGRESSIONS) makes the
    model picker count copilot-acp as signed in and probe it (``copilot --help``, ``--acp --stdio``),
    which the ``spawned == []`` check then sees, and the phone wheel's switched-off ACP client import.
    The CLIs are a test-host fact, not the turn's, like the ``cmd /c ver`` stand-in in :data:`_CHILD`.
    """
    keep = [str(Path(sys.executable).parent)]
    if sys.platform == "win32":
        keep.append(str(Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"))
    else:
        keep += ["/usr/bin", "/bin"]
    return {**os.environ, "PATH": os.pathsep.join(keep)}


@pytest.mark.parametrize("platform", ["android", "ios"])
def test_phone_boot_skips_relaunch_when_the_module_is_present(monkeypatch, platform):
    from hermes_cli import fork_install
    from hermes_cli.fork_install import launch_relaunch

    # The module is loaded and resolves on desktop. Its presence cannot opt a phone in.
    assert fork_install.relaunch_if_needed is launch_relaunch.relaunch_if_needed
    monkeypatch.setattr(sys, "platform", platform)
    with pytest.raises(ModuleNotFoundError) as refusal:
        fork_install.relaunch_if_needed
    assert refusal.value.name == launch_relaunch.__name__


@pytest.mark.slow_native
@pytest.mark.timeout(300)  # the phone case stages the wheel first (the packager's walk, ~40 s)
@pytest.mark.parametrize("wheel", ["phone", "full"])
def test_sign_in_and_one_chat_turn_leave_no_secret_on_disk_and_protect_the_history(tmp_path, wheel):
    """``phone``: the switched-off modules are absent. ``full``: every module is installed, so the
    background drain loads the process registry, whose import-time delegation recovery opens the
    state DB — the key must still be only in the host store."""
    from agent_runtime.install_roots import load_profile

    app = tmp_path / "app"
    profile = load_profile("bundled-phone")
    omitted = [top for row in profile.omitted_distributions for top in row["imports"]]
    if wheel == "phone":
        cwd = tmp_path / "wheel"
        off = _stage_phone_wheel(cwd)
    else:
        cwd, off = REPO_ROOT, tuple(profile.switched_off_modules)
    proc = subprocess.run([sys.executable, "-c", _CHILD, str(app), __file__, wheel, str(REPO_ROOT), json.dumps(off),
                           json.dumps(omitted), json.dumps(sorted(profile.packaging_forced_modules))],
                          cwd=cwd, env=_device_env(), capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=200, check=False)
    lines = [line for line in proc.stdout.splitlines() if line.startswith("RESULT ")]
    assert proc.returncode == 0 and lines, (proc.stdout[-3000:], proc.stderr[-6000:])
    result = json.loads(lines[-1][len("RESULT "):])

    assert result["turn"] == "completed", result["turn_tail"]
    assert result["reply"] == REPLY
    # MUTATION: bind the phone's serve doors without the chat core's hooks and the finished chat stays hidden.
    assert result["reserved"]["listed"], "a chat finished on the embedded serve is not listed"
    assert result["exit_code"] is not None, "the embedded serve did not end at EOF"
    # Positive controls: the key and the chat really travelled, and the history holds the chat.
    assert result["chat_auth"] and all(auth == f"Bearer {SECRET}" for auth in result["chat_auth"])
    assert result["key_in_store"]
    assert result["state_db_bytes"] > 0 and result["transcript"] == [CHAT, REPLY]
    # The phone boot asked the host to protect the history folder, once, before the serve ran.
    assert result["protected"] == [result["home"]]
    # The turn a phone's chat sends (runtime.chat.message) is RESERVED: its accept records the serve's
    # process identity, which on a phone (no psutil: the stand-in) comes from the platform's own read
    # (agent_runtime/vocabulary/process_start.py). The host's real psutil is hidden in the phone child, so a
    # psutil-only read refuses the accept here as it did on the Android emulator
    # (RT-PHONE-TURN-RESERVATION-NEEDS-PROCESS-IDENTITY). Positive control: the stand-in is in place.
    reserved = result["reserved"]
    if wheel == "phone":
        assert result["psutil_stand_in"], "the phone child ran on the host's psutil, not the stand-in"
    assert reserved["ack"].get("accepted") is True, reserved
    # The phone wheel: nothing on the turn path reached a switched-off module except through a
    # module-level seam (not even into an ImportError it swallowed), and no process was started —
    # no worker, no `hermes auth login`, no python/pip probe, no git probe. Positive control: the
    # recorder saw the auxiliary client probe for the optional managed runtime at its existing import seam.
    if wheel == "phone":
        assert (unseamed := _unseamed(result["attempted"])) == [], unseamed
        assert any(a["module"] == "hermes_cli.local_runtime" and
                   a["site"] == "agent/auxiliary_local_runtime.py" for a in result["attempted"]), result["attempted"]
        # The forced tree (lane G6): no directory scan — the tool registry's, the plugin loader's —
        # reached a forced module. Positive controls: the scan ran and imported the kept tools, and
        # the forced tree was there to find, through the path the entry mounted.
        scans = [a for a in result["attempted"]
                 if a["site"] == "tools/registry.py" or a["site"].startswith("hermes_cli/plugins")]
        assert scans == [], scans
        assert "tools.todo_tool" in result["scanned"], result["scanned"]
        forced = tmp_path / "phone_forced"
        assert str(forced / "tools") in result["tools_path"], result["tools_path"]
        assert Path(result["forced_origin"]) == forced / "tools" / "terminal_tool.py", result["forced_origin"]
        # Owner decisions D3-D5: every vault.* RPC answers that the vault is not here; a typed slash
        # command answers that slash commands are unavailable, from the worker's stand-in, before
        # any process; DuckDuckGo is not a web provider and its plugin never loaded. Positive
        # control: the other web providers registered (and the full wheel's ddgs does, below).
        absent = result["absent"]
        for method, frame in absent["vault"].items():
            assert "not in this installation" in frame["error"]["message"], (method, frame)
        assert "slash commands are unavailable on this device" in absent["slash"]["error"]["message"], absent
        assert "ddgs" not in absent["web_providers"] and absent["ddgs_loaded"] == [], absent
        assert absent["web_providers"], absent
    else:
        assert result["registry_loaded"]  # the full wheel really ran the recovery the seam routes
        assert "ddgs" in result["absent"]["web_providers"], result["absent"]  # the phone's check can see it
    assert result["spawned"] == []
    leaks = _leaks(app)
    assert SECRET not in leaks, leaks  # the key is only in the host store
    assert CHAT in leaks, leaks  # positive control: the scan reads the (OS-protected) history
    # Last, so every check above has run: the reserved turn runs on the serve's argv lane, with the turn
    # parser the embedded entry binds (this child has no conftest binding; RT-PHONE-TURN-NEEDS-THE-HARNESS-PARSER),
    # reaches the model (RT-PHONE-TURN-REFUSED-FOR-A-PROVIDER-SDK-THE-PHONE-DOES-NOT-USE) and replies.
    # Intelligence Chat's discussion service answered, and the work engine started.
    assert "result" in reserved["discussion"], reserved["discussion"]
    assert reserved["work_engine_failed"] == [], reserved["work_engine_failed"]
    if reserved["exit_code"] != 0:
        pytest.fail("the reserved turn did not complete: " + "\n".join(str(f.get("line", f)) for f in reserved["lines"]))
    assert reserved["model_requests"] >= 1 and reserved["reply_seen"], reserved


def test_an_unbound_host_store_is_refused_before_any_request(app):
    home = Path(os.environ["HERMES_HOME"])
    serve = EmbeddedServe(lambda _line: None, harness=serve_harness())
    with pytest.raises(binding.HostStoreNotBound):
        serve.start()
    serve.send(json.dumps({"jsonrpc": "2.0", "id": "x", "method": "runtime.map.list", "params": {}}))
    assert [p for p in app.rglob("*") if p.is_file()] == []  # nothing served, nothing written
    assert not (home / "state.db").exists()

    # A binding whose root does not hold the Hermes home gives its secret files no slot.
    FakeHostSecureStore().bind(profile="elsewhere", store_root=app.parent / "not-the-app")
    with pytest.raises(binding.OutsideStoreRoot):
        EmbeddedServe(lambda _line: None, harness=serve_harness()).start()
    binding.unbind_host_store()

    # A host that cannot protect the history folder is refused before any request.
    bare = FakeHostSecureStore()
    binding.bind_host_store(binding.HostStoreCallbacks(read=bare.read, write=bare.write, delete=bare.delete),
                            profile="phone", store_root=app)
    with pytest.raises(binding.HistoryProtectionMissing):
        EmbeddedServe(lambda _line: None, harness=serve_harness()).start()
    assert not (home / "state.db").exists()
    binding.unbind_host_store()

    # Positive control: bound over the app folder, the same entry serves — and asked the host to
    # protect the Hermes home before its serve thread existed.
    store = FakeHostSecureStore()
    store.bind(profile="phone", store_root=app)
    frames = Frames()
    serve = EmbeddedServe(frames.on_frame, harness=serve_harness())
    serve.start()
    assert store.protected == [str(home)]
    serve.close()
    assert serve.wait(60) is not None
    assert any(f.get("event") == "ready" for f in frames.frames)


def test_the_loop_placeholders_are_registered_before_the_serve_thread(app, monkeypatch):
    from agent_runtime.chat_tools import loop_tool_lifecycles

    seen: list = []
    monkeypatch.setattr(loop_tool_lifecycles, "ensure_lifecycle_placeholders",
                        lambda: seen.append(threading.active_count()) or ())
    FakeHostSecureStore().bind(profile="phone", store_root=app)
    threads_before = threading.active_count()
    serve = EmbeddedServe(lambda _line: None, harness=serve_harness())
    serve.start()
    serve.close()
    assert serve.wait(60) is not None
    assert seen == [threads_before]


def test_the_spawn_stand_ins_are_installed_before_the_serve_thread(app, monkeypatch):
    """The phone entry rebinds upstream's process-starting functions (``agent_runtime.phone.spawn_stand_ins``)
    before any request can import the code that calls them — the same moment as the placeholders."""
    from agent_runtime.phone import spawn_stand_ins

    # Thread identity, not ``threading.active_count()``: a daemon thread leaked by an earlier test
    # file can exit between two counts (``[6] == [7]`` after tests/test_harness_usage.py, 2026-10-15).
    seen: list = []
    monkeypatch.setattr(spawn_stand_ins, "ensure_spawn_stand_ins",
                        lambda: seen.append(frozenset(threading.enumerate())) or ())
    FakeHostSecureStore().bind(profile="phone", store_root=app)
    serve = EmbeddedServe(lambda _line: None, harness=serve_harness())
    serve.start()
    serve_thread = serve._thread
    serve.close()
    assert serve.wait(60) is not None
    assert serve_thread is not None and len(seen) == 1
    assert serve_thread not in seen[0]


def test_the_phone_native_libraries_load_before_the_serve_thread(app, monkeypatch):
    """Android's Pillow needs its image libraries loaded by path before anything imports ``PIL``
    (``agent_runtime.phone.native_libs``, RT-PHONE-PILLOW-ANDROID): the phone entry loads them before
    its serve thread starts, so no request can reach Pillow first."""
    from agent_runtime.phone import native_libs as phone_native_libs

    seen: list = []
    monkeypatch.setattr(phone_native_libs, "load_phone_native_libs",
                        lambda: seen.append(frozenset(threading.enumerate())) or [])
    FakeHostSecureStore().bind(profile="phone", store_root=app)
    serve = EmbeddedServe(lambda _line: None, harness=serve_harness())
    serve.start()
    serve_thread = serve._thread
    serve.close()
    assert serve.wait(60) is not None
    assert serve_thread is not None and len(seen) == 1
    assert serve_thread not in seen[0]


def test_the_phone_tls_anchors_are_named_before_the_serve_thread(app, monkeypatch):
    """A phone's OpenSSL store is empty, so the phone entry names certifi's bundle
    (``agent_runtime.phone.tls_trust``, RT-PHONE-TLS-TRUST-UNPROVEN) before its serve thread starts,
    so no request can build an HTTPS client first."""
    from agent_runtime.phone import tls_trust as phone_tls_trust

    seen: list = []
    monkeypatch.setattr(phone_tls_trust, "ensure_phone_tls_trust",
                        lambda: seen.append(frozenset(threading.enumerate())))
    FakeHostSecureStore().bind(profile="phone", store_root=app)
    serve = EmbeddedServe(lambda _line: None, harness=serve_harness())
    serve.start()
    serve_thread = serve._thread
    serve.close()
    assert serve.wait(60) is not None
    assert serve_thread is not None and len(seen) == 1
    assert serve_thread not in seen[0]


def test_a_turn_on_a_second_profile_reads_the_catalog_the_serve_root_chose(app, monkeypatch):
    """The phone bundle turns pydantic's contracts off in the serve root's config; a turn on an agent
    with its own profile reads that profile's config, which names no switch. The embedded serve pins
    the catalog for the process at start, so the second profile reads it too and never imports
    pydantic (RT-FU-A-PHONE-AGENT-WITH-ITS-OWN-PROFILE-SENDS-WITHOUT-PYDANTIC: every such turn on the
    owner's phone ended "No module named 'pydantic'"). Positive control: before the serve starts, the
    second profile reads the default (on). Killing mutation: ``pin_contract_registry`` returns before
    pinning -> red."""
    from agent_runtime.install_roots import contract_seam

    monkeypatch.setattr(contract_seam, "_catalog_forced", False)
    root = Path(os.environ["HERMES_HOME"])
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.yaml").write_text("tui_gateway:\n  pydantic_contracts: false\n", encoding="utf-8")
    agent_home = root / "profiles" / "neko"
    agent_home.mkdir(parents=True)
    (agent_home / "config.yaml").write_text("model:\n  default: gpt-6.2-sol\n", encoding="utf-8")

    def on_agent_profile() -> bool:
        with monkeypatch.context() as scoped:
            scoped.setenv("HERMES_HOME", str(agent_home))
            return contract_seam.pydantic_contracts_enabled()

    assert contract_seam.pydantic_contracts_enabled() is False  # the serve root's own switch
    assert on_agent_profile() is True  # positive control: the agent's profile alone reads "on"

    FakeHostSecureStore().bind(profile="phone", store_root=app)
    serve = EmbeddedServe(lambda _line: None, harness=serve_harness())
    serve.start()
    serve.close()
    assert serve.wait(60) is not None
    assert on_agent_profile() is False
    assert contract_seam.contract_registry().__name__ == "agent_runtime.install_roots.contract_catalog"


def test_the_phone_entry_serves_the_phone_platform_hint(app, monkeypatch):
    """The phone agent is told its limits through upstream's ``PLATFORM_HINTS["phone"]``, which the
    embedded serve (the phone's entry) fills before it serves a request — ``agent/prompt_builder.py``
    keeps upstream's bytes (lane h11-fp). Positive control: the key is absent until the entry runs.
    Killing mutation (recorded in the commit): drop the install call from ``EmbeddedServe._run`` -> red."""
    from agent.prompt_builder import PLATFORM_HINTS
    from agent.system_prompt import _default_platform_hint
    from agent_runtime.install_roots import phone_platform_hint

    monkeypatch.delitem(PLATFORM_HINTS, "phone", raising=False)
    assert _default_platform_hint("phone") == ""
    FakeHostSecureStore().bind(profile="phone", store_root=app)
    serve = EmbeddedServe(lambda _line: None, harness=serve_harness())
    serve.start()
    serve.close()
    assert serve.wait(60) is not None
    assert _default_platform_hint("phone") == PLATFORM_HINTS["phone"] == phone_platform_hint()
