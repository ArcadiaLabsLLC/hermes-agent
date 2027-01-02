"""The shorter start of the chat owner leaves out nothing another start needs."""

import asyncio
import importlib
import importlib.util
import json
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.machinery import PathFinder
from types import SimpleNamespace

import pytest
from gateway.run_platform_reconcile import GatewayPlatformReconcileMixin

from agent import bedrock_adapter
from agent_runtime.serve import quicken_owner_start, shorten_the_gateways_start
from agent_runtime.serve.lifecycle import owner_start
from agent_runtime.vocabulary import forget_rebind, when_whole


def test_a_full_gateway_still_watches_its_messaging_platforms(monkeypatch):
    started = []

    async def watch(self):
        started.append(self)

    monkeypatch.setattr(GatewayPlatformReconcileMixin, "_start_primary_platform_watch", watch)
    shorten_the_gateways_start()
    full, for_chats = GatewayPlatformReconcileMixin(), GatewayPlatformReconcileMixin()
    for_chats._sessions_only = True
    asyncio.run(full._start_primary_platform_watch())
    asyncio.run(for_chats._start_primary_platform_watch())
    assert started == [full]


def test_a_full_gateway_waits_for_its_engine(monkeypatch):
    """An owner of chats opens while it still loads; a messaging app's message never meets half an engine."""
    from gateway.run_startup import GatewayStartupMixin

    waited = []

    async def wait(self):
        waited.append(self)

    monkeypatch.setattr(GatewayStartupMixin, "_await_startup_warmup", wait)
    shorten_the_gateways_start()
    full, for_chats = GatewayStartupMixin(), GatewayStartupMixin()
    for_chats._sessions_only = True
    asyncio.run(full._await_startup_warmup())
    asyncio.run(for_chats._await_startup_warmup())
    assert waited == [full]


def test_one_list_of_tools_asks_for_the_account_once():
    """Each list asks anew, and a fresh answer is never one from before."""
    asked = []
    account = SimpleNamespace(get_nous_portal_account_info=lambda **how: asked.append(how) or len(asked))
    owner_start._ask_for_the_account_once(account)
    ask = account.get_nous_portal_account_info
    schemas = SimpleNamespace(_compute_tool_definitions=lambda: [ask(), ask(), ask(force_fresh=True), ask()])
    owner_start._look_once_for_one_list_of_tools(schemas)
    assert schemas._compute_tool_definitions() == [1, 1, 2, 1] and schemas._compute_tool_definitions() == [3, 3, 4, 3]


def test_what_a_first_turn_needs_is_loaded_before_a_person_waits_for_it(monkeypatch, tmp_path):
    (tmp_path / "a_first_turn_needs_this.py").write_text("")
    monkeypatch.syspath_prepend(tmp_path)
    for name in owner_start._A_FIRST_TURN_LOADS:  # a module that was moved would be left to the first turn unsaid
        if name.startswith(("agent.", "agent_runtime.", "approval.", "bots.", "gateway.", "hermes_cli.", "speech.", "terminal_backends.",
                            "tools.", "tui_gateway.")):
            assert importlib.util.find_spec(name), name
    monkeypatch.setattr(owner_start, "_A_FIRST_TURN_LOADS", ("not_in_this_install", "a_first_turn_needs_this"))
    warmed, bootstrap = [], SimpleNamespace(warm_openai_sdk=lambda: warmed.append(1))
    for _again in range(2):
        owner_start._load_what_a_first_turn_needs(bootstrap)
    try:
        bootstrap.warm_openai_sdk()
        assert warmed == [1] and "a_first_turn_needs_this" in sys.modules
    finally:
        sys.modules.pop("a_first_turn_needs_this", None)


def test_what_a_first_turn_loads_is_loaded_ahead_by_the_next_start(monkeypatch, tmp_path, isolate_agent_runtime_root):
    from agent_runtime.serve.lifecycle import turn_steps
    from agent_runtime.store import a_message_begins, first_turn_loads
    from agent_runtime.store.locations import derived_cache_dir
    from agent_runtime.vocabulary import reset_all_process_state

    program, elsewhere, kept = tmp_path / "program", tmp_path / "elsewhere", derived_cache_dir() / "first_turn_modules.json"
    for folder, name in ((program, "part_of_a_turn"), (elsewhere, "not_hermes_own")):
        folder.mkdir()
        (folder / f"{name}.py").write_text("")
        monkeypatch.syspath_prepend(folder)
    monkeypatch.setattr(first_turn_loads, "_PROGRAM", program)
    monkeypatch.setattr(owner_start, "_A_FIRST_TURN_LOADS", ())
    bootstrap = SimpleNamespace(warm_openai_sdk=lambda: None)
    owner_start._load_what_a_first_turn_needs(bootstrap)
    loaded = []

    def turn():
        loaded.append("part_of_a_turn" in sys.modules)
        importlib.import_module("part_of_a_turn"), importlib.import_module("not_hermes_own")

    def a_start():
        reset_all_process_state()
        for name in ("part_of_a_turn", "not_hermes_own"):
            sys.modules.pop(name, None)
        bootstrap.warm_openai_sdk()
        assert "not_hermes_own" not in sys.modules
        a_message_begins()
        turn_steps._step("commit_and_publish", "answer saved", turn)()

    try:
        a_start(), a_start()
        assert loaded == [False, True]
        wrote = json.loads(kept.read_text())
        assert wrote["modules"] == ["part_of_a_turn"]
        kept.write_text(json.dumps({**wrote, "modules": ["gone", "not_hermes_own", "../part_of_a_turn", 7, "part_of_a_turn"]}))
        a_start()
        kept.write_text(json.dumps({**wrote, "hermes": "another"}))
        a_start()
        assert loaded == [False, True, True, False]
    finally:
        for name in ("part_of_a_turn", "not_hermes_own"):
            sys.modules.pop(name, None)


def test_a_first_turn_finds_hermes_words_read(monkeypatch):
    from agent import i18n

    monkeypatch.setattr(owner_start, "_A_FIRST_TURN_LOADS", ())
    read, real = [], i18n._load_catalog
    monkeypatch.setattr(i18n, "_load_catalog", lambda *about: read.append(about) or real(*about))
    bootstrap = SimpleNamespace(warm_openai_sdk=lambda: None)
    owner_start._load_what_a_first_turn_needs(bootstrap)
    bootstrap.warm_openai_sdk()
    assert read


@pytest.mark.parametrize("provider, loaded", [("openrouter", False), ("anthropic", True)])
def test_anthropics_library_waits_for_an_agent_that_uses_it(monkeypatch, tmp_path, provider, loaded,
                                                            isolate_agent_runtime_root):
    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona
    from hermes_constants import get_hermes_home

    (get_hermes_home() / "config.yaml").write_text(json.dumps({"model": {"provider": provider, "default": "claude-opus-4-6"}}))
    AgentStore().save(AgentPersona(id="writer", display_name="Writer", role="agent"))
    (tmp_path / "library_of_anthropic.py").write_text("")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setattr(owner_start, "_A_FIRST_TURN_LOADS", ())
    monkeypatch.setattr(owner_start, "_BY_THE_WAY_A_MODEL_SPEAKS", {"anthropic_messages": "library_of_anthropic"})
    bootstrap = SimpleNamespace(warm_openai_sdk=lambda: None)
    owner_start._load_what_a_first_turn_needs(bootstrap)
    try:
        bootstrap.warm_openai_sdk()
        assert ("library_of_anthropic" in sys.modules) is loaded
    finally:
        sys.modules.pop("library_of_anthropic", None)


def test_a_module_another_thread_still_imports_is_changed_when_whole(monkeypatch, tmp_path):
    """The gateway, while its owner's plugins load beside it."""
    (tmp_path / "half_loaded_gateway.py").write_text(
        "import threading\nbegun, go_on = threading.Event(), threading.Event()\n"
        "begun.set()\ngo_on.wait(5)\ndef search(): pass\n")
    monkeypatch.syspath_prepend(tmp_path)
    changed = threading.Event()

    def change(module):
        assert module.search
        changed.set()

    importing = threading.Thread(target=importlib.import_module, args=("half_loaded_gateway",))
    importing.start()
    try:
        while not hasattr(sys.modules.get("half_loaded_gateway"), "go_on"):
            time.sleep(0.001)
        when_whole("half_loaded_gateway", "test", change)
        assert not changed.is_set()
        sys.modules["half_loaded_gateway"].go_on.set()
        assert changed.wait(5)
    finally:
        importing.join(5)
        forget_rebind("half_loaded_gateway", "test")
        sys.modules.pop("half_loaded_gateway", None)


def test_a_module_loaded_at_the_same_moment_is_changed_too(monkeypatch, tmp_path):
    """The other thread has looked for changes already, and the module is not there yet."""
    (tmp_path / "just_begun_gateway.py").write_text("def search(): pass\n")
    monkeypatch.syspath_prepend(tmp_path)
    looked, go_on, changed = threading.Event(), threading.Event(), threading.Event()

    class AfterTheLook:
        def find_spec(self, name, path=None, target=None):
            if name == "just_begun_gateway":
                looked.set()
                go_on.wait(5)

    # Before the one that reads folders, wherever it stands: a library may have put its own behind it.
    reads_folders = sys.meta_path.index(PathFinder)
    monkeypatch.setattr(sys, "meta_path", [*sys.meta_path[:reads_folders], AfterTheLook(), *sys.meta_path[reads_folders:]])
    importing = threading.Thread(target=importlib.import_module, args=("just_begun_gateway",))
    importing.start()
    try:
        assert looked.wait(5) and "just_begun_gateway" not in sys.modules
        when_whole("just_begun_gateway", "test", lambda module: module.search and changed.set())
        assert not changed.is_set()
        go_on.set()
        assert changed.wait(5)
    finally:
        go_on.set()
        importing.join(5)
        forget_rebind("just_begun_gateway", "test")
        sys.modules.pop("just_begun_gateway", None)


_A_REQUEST_DURING_THE_WARM_UP = """
import asyncio, sys, threading, time
from types import SimpleNamespace
from agent_runtime.chat_binding.acting_account import _dispatched

async def dispatch(connection, request):
    from tui_gateway.contracts.registry import METHODS
    return len(METHODS)

assert "tui_gateway.contracts" not in sys.modules
warm_up = threading.Thread(target=__import__, args=("tui_gateway.contracts",))
warm_up.start()
registry = "tui_gateway.contracts.registry"
while registry not in sys.modules or getattr(sys.modules[registry].__spec__, "_initializing", False):
    time.sleep(0)
found = asyncio.run(_dispatched(dispatch, SimpleNamespace(), {"method": "session.create"}))
warm_up.join()
from tui_gateway.contracts.registry import METHODS
print(found == len(METHODS) > 0, found)
"""


_A_REQUEST_AS_THE_WARM_UP_BEGINS = """
import asyncio, importlib, threading
from types import SimpleNamespace
import gateway.session_controls
from agent_runtime.chat_binding.acting_account import _dispatched
from agent_runtime.serve.lifecycle.owner_start import _A_FIRST_TURN_LOADS

async def dispatch(connection, request):
    return "answered"

async def first_request():
    together.wait()
    return await _dispatched(dispatch, SimpleNamespace(), {"method": "session.create"})

together = threading.Barrier(2)

def warm_up():
    together.wait()
    for name in _A_FIRST_TURN_LOADS:
        if name.startswith("tui_gateway."):
            importlib.import_module(name)
    print("warm")

warming = threading.Thread(target=warm_up)
warming.start()
print(asyncio.run(first_request()))
warming.join()
"""


def test_a_request_as_the_warm_up_begins_is_answered():
    """MUTATION: warm ``tui_gateway.contracts.registry`` and the first new chat fails with a deadlock, or the warm-up does."""
    ran = subprocess.run([sys.executable, "-c", _A_REQUEST_AS_THE_WARM_UP_BEGINS], capture_output=True, text=True, timeout=25)
    assert sorted(ran.stdout.split()) == ["answered", "warm"], ran.stdout + ran.stderr


def test_a_request_during_the_warm_up_finds_every_method_declared():
    ran = subprocess.run([sys.executable, "-c", _A_REQUEST_DURING_THE_WARM_UP], capture_output=True, text=True, timeout=20)
    assert ran.stdout.startswith("True"), ran.stdout + ran.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="other systems look in one call")
def test_stores_that_open_together_look_in_turn_each_for_itself(monkeypatch, tmp_path):
    """A look that fails passes the turn on, and one that hangs holds the others up for a moment only."""
    from persistence.sqlite._state import dbfile

    looking, together, looks, hangs = [], [], [], threading.Event()

    def open_files():
        looking.append(1)
        looks.append(1)
        together.append(len(looking))
        try:
            if len(looks) == 5:
                raise OSError("a process went away")
            if len(looks) == 7:
                hangs.wait(10)
            time.sleep(0.01)
            yield from ()
        finally:
            looking.pop()

    monkeypatch.setattr(dbfile, "_iter_proc_fd_targets", open_files)
    monkeypatch.setattr(owner_start, "_TURN_WITHIN_S", 5)
    quicken_owner_start()

    def opens(count):
        stores = [threading.Thread(target=dbfile.refuse_deleted_wal_generation, args=(tmp_path / f"{n}.db",))
                  for n in range(count)]
        for store in stores:
            store.start()
        return stores

    for store in opens(6):
        store.join(5)
    assert together == [1] * 6
    monkeypatch.setattr(owner_start, "_TURN_WITHIN_S", 0.1)
    hanging, = opens(1)
    while len(looks) < 7:
        time.sleep(0.001)
    try:
        after, = opens(1)
        after.join(5)
        assert not after.is_alive() and hanging.is_alive() and len(looks) == 8
    finally:
        hangs.set()
        hanging.join(5)


class _AmazonMachine(BaseHTTPRequestHandler):
    """The machine address as an Amazon computer (or aws-vault on a laptop) answers it."""

    def log_message(self, *_args):
        pass

    def _say(self, text):
        self.send_response(200)
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text.encode())

    def do_PUT(self):
        self._say("token")

    def do_GET(self):
        self._say("its-role" if self.path.endswith("/security-credentials/") else json.dumps({
            "Code": "Success", "AccessKeyId": "stand-in", "SecretAccessKey": "stand-in", "Token": "stand-in",
            "Expiration": "2099-01-01T00:00:00Z"}))


@pytest.fixture
def no_other_sign_in(monkeypatch, tmp_path):
    import os

    for name in [name for name in os.environ if name.startswith("AWS_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "config"))
    # Unwrapped, so that each test's knock is its own.
    chain = bedrock_adapter._boto3_chain_has_credentials
    monkeypatch.setattr(bedrock_adapter, "_boto3_chain_has_credentials", getattr(chain, "__wrapped__", chain))


def test_a_person_on_an_amazon_machine_keeps_its_sign_in(monkeypatch, no_other_sign_in):
    """Found at the usual address, and at one the person named; there nothing is knocked at."""
    machine = ThreadingHTTPServer(("127.0.0.1", 0), _AmazonMachine)
    threading.Thread(target=machine.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(owner_start, "_AMAZON_METADATA", machine.server_address)
        quicken_owner_start()
        monkeypatch.setenv("AWS_EC2_METADATA_SERVICE_ENDPOINT", f"http://127.0.0.1:{machine.server_port}")
        assert bedrock_adapter.has_aws_credentials()
        asked = []
        monkeypatch.setattr(bedrock_adapter, "_boto3_chain_has_credentials", lambda **how: asked.append(how))
        monkeypatch.delenv("AWS_EC2_METADATA_SERVICE_ENDPOINT")
        quicken_owner_start()
        bedrock_adapter.has_aws_credentials()
        assert asked == [{"instance_metadata": True}]
    finally:
        machine.shutdown()
        machine.server_close()


def test_elsewhere_the_amazon_address_is_knocked_at_once_and_other_sign_ins_are_found(
        monkeypatch, no_other_sign_in, tmp_path):
    knocks = []

    def nobody(self, address):
        knocks.append(address)
        return 111

    monkeypatch.setattr(owner_start.socket, "socket", type("Knock", (socket.socket,), {"connect_ex": nobody}))
    quicken_owner_start()
    assert [bedrock_adapter.has_aws_credentials() for _ in range(3)] == [False] * 3
    assert knocks == [("169.254.169.254", 80)]
    (tmp_path / "config").write_text("[default]\naws_access_key_id = stand-in\naws_secret_access_key = stand-in\n")
    assert bedrock_adapter.has_aws_credentials()
