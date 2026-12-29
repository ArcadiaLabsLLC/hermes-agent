"""The desktop bundle runs a chat on its session owner.

``app/`` is assembled as the packager does, by the real ``bundled-desktop`` profile over the real tree, and stamped as
Eternia stamps it; an interpreter that sees only that tree and the third-party libraries starts ``harness serve``, attaches a
session owner in its own process and completes a turn with tool calls on a scripted model. The libraries themselves are the
closure's to prove (the packager refuses one the kept code imports and the bundle lacks), so they are not narrowed here.

Killing mutations, each tried 2026-12-22: drop ``pm.security_packages`` from the profile's roots -> ``search_files`` answers
"No module named"; drop ``delegation`` from its plugins -> no helper; write no stamp -> no switch is on.

The plan is a real walk whose file reads are kept (10 s; 60 s when none is) and the chat 25 s, at a load of 25.
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import shutil
import subprocess
import sys
import sysconfig
import threading
import uuid
from importlib.util import cache_from_source
from pathlib import Path

import pytest

from agent_runtime.install_roots import load_profile
from scripts.bundle_profile_closure import ROOT, module_index, walking_for
from scripts.bundle_profile_package import first_party_files
from scripts.bundles.bundle_files import tracked_files
from scripts.bundles.judged_absences import absence_problems
from scripts.bundles.kept_reads import kept_reads
from scripts.bundles.plan import Plan, first_party_plan
from scripts.bundles.targets import marker_env
from tests._downstream.load_wait import async_wait_for
from tests.waiting import wait_until

pytestmark = [pytest.mark.timeout(150),
              pytest.mark.skipif(not sys.platform.startswith("linux"), reason="assembles and runs the Linux bundle")]
TARGET = "linux-x64"
#: What Eternia's staging writes into ``app/`` (EterniaLauncher ``scripts/ci/bundled_hermes/edition.py``).
STAMP = {"payload": "bundled", "distribution": "Eternia", "updateMechanism": "external"}
SHELL = {"terminal", "process_manage", "execute_code", "browser_exec", "computer_use"}


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    """``(python, app, problems)``: the assembled tree, the interpreter that sees it, and the profile's unjudged absences."""
    out = tmp_path_factory.mktemp("bundle")
    manifest, tracked = load_profile("bundled-desktop"), tracked_files()
    index, app = module_index(plugins=manifest.packaging_plugins), out / "app"
    with kept_reads(), walking_for([TARGET], {TARGET: marker_env(TARGET, "3.14.7")}):
        modules, pinned, _ = first_party_plan(manifest, index)
        problems = absence_problems(manifest, modules, index, tracked)
    plan = Plan(profile=manifest.profile, target=TARGET, python_version="3.14.7", first_party=modules, pinned=pinned,
                distributions=set())
    # With its compiled copy where this checkout has one: the interpreter checks it by the source's time and size.
    put = os.link if os.stat(ROOT).st_dev == os.stat(out).st_dev else shutil.copy2
    for rel in first_party_files(plan, index, tracked, manifest.packaging_resources, manifest.excluded_data):
        for file in (ROOT / rel, *([Path(cache_from_source(str(ROOT / rel)))] if rel.endswith(".py") else [])):
            if file.is_file():
                (app / file.relative_to(ROOT)).parent.mkdir(parents=True, exist_ok=True)
                put(file, app / file.relative_to(ROOT))
    (app / "install-stamp.json").write_text(json.dumps(STAMP), encoding="utf-8")
    (app / ".hermes_build_sha").write_text("a" * 40 + "\n", encoding="utf-8")
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", "--symlinks", str(out / "python")], check=True, timeout=60)
    [site] = (out / "python" / "lib").glob("python3.*/site-packages")
    (site / "bundle.pth").write_text(f"{app}\n{sysconfig.get_paths()['purelib']}\n", encoding="utf-8")
    return out / "python" / "bin" / "python3", app, problems


class _Serve:
    def __init__(self, python, env, cwd):
        self._log, self.started = open(cwd / "serve.err", "ab"), (python, env, cwd)
        self.process = subprocess.Popen([str(python), "-I", "-m", "hermes_cli.main", "harness", "serve", "--ndjson"], env=env,
                                        cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._log, text=True)
        self._answers, self._ready = {}, threading.Event()
        threading.Thread(target=self._read, daemon=True).start()
        assert self._ready.wait(120) and self.process.poll() is None, (cwd / "serve.err").read_text(errors="replace")[-3000:]

    def _read(self):
        for line in self.process.stdout:
            frame = json.loads(line)
            if frame.get("event") == "ready":
                self._ready.set()
            if frame.get("id") in self._answers and ("result" in frame or "error" in frame):
                self._answers[frame["id"]].put(frame)
        self._ready.set()

    def call(self, method, **params):
        request = uuid.uuid4().hex
        self._answers[request] = queue.Queue()
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": request, "method": method, "params": params}) + "\n")
        self.process.stdin.flush()
        answer = self._answers[request].get(timeout=120)
        assert "result" in answer, answer
        return answer["result"]

    def quit(self):
        """Eternia closes: this serve ends, and with it every process that runs from the bundle."""
        import psutil

        self.process.stdin.close()
        mine = [p for p in psutil.process_iter() if _runs_from(p, self.started[0].parent.parent)]
        for process in mine:
            process.terminate()
        for process in psutil.wait_procs(mine, timeout=20)[1]:
            process.kill()


@pytest.fixture
def installed(bundle, tmp_path, monkeypatch):
    """``(serve, model, agent, home)``: the bundle's serve over a fresh install whose agent ``neko`` talks to a scripted model."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona
    from hermes_cli.profiles import create_profile, get_profile_dir
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.agent_runtime.session_owner import _Model

    root, model = tmp_path / "install", _Model()
    (root / "profiles").mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(root))
    for name in ("base", "neko"):
        create_profile(name, no_alias=True, no_skills=True)
        (get_profile_dir(name) / "config.yaml").write_text(
            f"model:\n  provider: custom\n  base_url: {model.base_url}\n  default: test-model\n  api_key: k\n"
            "  context_length: 128000\n", encoding="utf-8")
    home = get_profile_dir("neko")
    ours = {"HERMES_HOME": str(root / "profiles" / "base"), "HERMES_HEAD_HOME": str(root / "profiles" / "base"),
            "HERMES_AGENT_RUNTIME_ROOT": str(root / "agent-runtime"), "HERMES_SESSION_OWNER_CHATS": "1",
            "ETERNIA_HERMES_ROOT": str(root), "HERMES_GATEWAY_LOCK_DIR": str(root / "gateway-locks"),
            "HERMES_LAUNCHER_SPAWNED": "1", "HERMES_KANBAN_DISPATCH_IN_GATEWAY": "0",
            "HERMES_TELEGRAM_DISABLE_FALLBACK_IPS": "1"}  # it would look Telegram's addresses up
    for name, value in ours.items():
        monkeypatch.setenv(name, value)
    AgentStore().save(AgentPersona(id="neko", display_name="Neko", role="agent", hermes_profile="neko"))
    agent = mint_instance("neko").id
    env = {"HOME": str(tmp_path / "home"), "PATH": "/usr/bin:/bin", "NO_PROXY": "127.0.0.1,localhost", "LANG": "C.UTF-8",
           "AWS_EC2_METADATA_DISABLED": "true", **ours}  # no model is set at the root: a start would ask that address 6 s
    (tmp_path / "home").mkdir()
    serve = _Serve(bundle[0], env, tmp_path)
    yield serve, model, agent, home
    serve.quit()
    model.server.shutdown()


def _runs_from(process, folder: Path) -> bool:
    import psutil

    try:
        return any(arg.startswith(f"{folder}/") for arg in process.cmdline()[:1])
    except psutil.Error:
        return False


async def _turns(serve, agent, *scripts):
    """Attach, open a chat of ``agent`` and run one turn per script; the owner's pid as the lock names it."""
    import websockets

    from hermes_cli.gateway_client import GATEWAY_WS_TICKET_PREFIX, GatewayClient

    at = await asyncio.to_thread(serve.call, "runtime.gateway.attach")
    async with websockets.connect(at["url"], subprotocols=[at["protocol"], GATEWAY_WS_TICKET_PREFIX + at["ticket"]],
                                  max_size=None) as socket, GatewayClient(socket) as client:
        chat = (await client.rpc("session.create", profile="neko", request_id=uuid.uuid4().hex, source="gui"))["session_id"]
        await client.rpc("plugin.eternia-harness.chat_owner.stamp", profile="neko", session_id=chat,
                         persona_instance_id=agent, client_scope=None)
        for script in scripts:
            script()
            admitted = (await client.rpc("prompt.submit", profile="neko", session_id=chat, text="go",
                                         submission_id=uuid.uuid4().hex))["admission_id"]
            async def ended():
                receipt = await client.rpc("prompt.receipt", profile="neko", session_id=chat, admission_id=admitted)
                return receipt if receipt["status"] == "terminal" else None

            receipt = await async_wait_for(ended, 60)
            assert receipt["outcome"] == "completed", receipt


def test_every_absence_of_the_desktop_bundle_is_judged_in_its_profile(bundle):
    assert bundle[2] == []


# Starts the assembled bundle's own ``harness serve`` and the session owner it spawns, both on a loopback port with HOME, the
# install root and the runtime root under this test's folder; the fixture ends each process that runs from the bundle.
@pytest.mark.live_system_guard_bypass
def test_the_bundle_answers_a_chat_on_its_session_owner_with_its_tools_and_no_shell(bundle, installed, tmp_path):
    python, app, _problems = bundle
    serve, model, agent, home = installed
    says = subprocess.run([str(python), "-I", "-c",
                           "import json\nfrom agent_runtime.install_roots.install_switches import install_switches\n"
                           "print(json.dumps(len(install_switches())))"], capture_output=True, text=True, timeout=60)
    assert json.loads(says.stdout or "0"), says.stderr  # the stamp makes it the bundled edition

    call = lambda tool, **args: {"tool": tool, "args": args}  # noqa: E731

    def tools():
        model.script = [call("search_files", pattern="context_length", path=str(home)),
                        call("terminal", command=f"touch {tmp_path / 'ran'}"), {"text": "found"}]

    def helper():
        model.script = [call("delegate_task", goal="look", context="x"), {"text": "helped"}, {"text": "ok"}, {"text": "ok"}]

    asyncio.run(_turns(serve, agent, tools, helper))
    answers = model.tool_results()
    assert "config.yaml" in answers[0] and "No module named" not in str(answers)
    assert '"dispatched"' in str(answers)  # a helper started
    assert not (tmp_path / "ran").exists()
    assert not any(SHELL & model.tools(i) for i in range(len(model.requests)))
    import psutil

    owners = [p for p in psutil.process_iter() if _runs_from(p, python.parent.parent) and "gateway" in p.cmdline()]
    assert len(owners) == 1 and owners[0].pid != serve.process.pid


#: Points Discord's and Slack's own library at the stand-in: neither takes an address from the settings, as Telegram's does.
_POINT = {"discord": """import discord.gateway, discord.http, yarl
discord.http.Route.BASE = "http://127.0.0.1:{port}/api/v10"
discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY = yarl.URL("ws://127.0.0.1:{port}/")
""", "slack": """from slack_sdk.web.async_base_client import AsyncBaseClient
made = AsyncBaseClient.__init__
def here(client, *args, **kwargs):
    made(client, *args, **kwargs)
    client.base_url = "http://127.0.0.1:{port}/api/"
AsyncBaseClient.__init__ = here
"""}


def _stand_in(name, config, site):
    """``(app, tokens, push)`` of a stand-in of ``name`` on loopback, which the bundle's bot will talk to."""
    from tests.agent_runtime.fake_bot_api_server import BOT_ID, FakeTelegram
    from tests.agent_runtime.fake_chat_apps import FakeDiscord, FakeSlack

    if name == "telegram":
        token = f"{BOT_ID}:stand-in-{'x' * 26}"
        app = FakeTelegram(token)
        config.write_text(config.read_text(encoding="utf-8")
                          + f"platforms:\n  telegram:\n    extra:\n      base_url: {app.base_url}\n", encoding="utf-8")
        return app, {"TELEGRAM_BOT_TOKEN": token}, lambda: app.push_message("hi", user_id=42)
    app = {"discord": FakeDiscord, "slack": FakeSlack}[name]()
    (site / "point_at_the_stand_in.py").write_text(_POINT[name].format(port=app.port), encoding="utf-8")
    (site / "point.pth").write_text("import point_at_the_stand_in\n", encoding="utf-8")  # after bundle.pth
    return app, app.tokens, lambda: app.push("hi", "42")


# As above, with a stand-in of the chat app on loopback.
@pytest.mark.live_system_guard_bypass
@pytest.mark.parametrize("name", ["telegram", "discord", "slack"])
def test_a_bot_set_up_in_the_installed_edition_answers_once_eternia_was_closed_and_opened(bundle, installed, name):
    """These three apps' folders come along and no other's, without what their libraries and adapters can use and the
    bundle leaves out. MUTATION: drop ``plugins.platforms.<name>.adapter`` from the profile's roots -> it never connects."""
    from tests.agent_runtime.telegram_extra import require_telegram_extra

    require_telegram_extra()
    for package in ("discord", "slack_bolt"):
        if os.environ.get("HERMES_REQUIRE_CHAT_APP_EXTRAS") != "1":
            pytest.importorskip(package, reason="the `discord` and `slack` extras")
    python, app, _problems = bundle
    adapters = {p.name for p in (app / "plugins" / "platforms").iterdir() if (p / "adapter.py").exists()}
    # Code outside the messaging part asks the last two for a word; the bundle connects neither.
    assert adapters == {"telegram", "discord", "slack", "a2a", "whatsapp_cloud"}
    assert (app / f"plugins/platforms/{name}/plugin.yaml").is_file()
    [site] = (python.parent.parent / "lib").glob("python3.*/site-packages")
    for absent in ("tornado", "markdown", "nacl", "davey"):  # found before the libraries, as if it were not there
        (site / f"{absent}.py").write_text("raise ImportError('not in the bundle')\n", encoding="utf-8")
    serve, model, agent, home = installed
    chat_app, tokens, push = _stand_in(name, home / "config.yaml", site)
    bot = {"client_scope": None, "persona_instance_id": agent, "platform": name}

    try:
        serve.call("runtime.messaging.bot.add", **bot)
        serve.call("runtime.messaging.switch", client_scope=None, on=True, keep_answering=False)
        for key, token in tokens.items():
            serve.call("runtime.messaging.token.set", **bot, key=key, token=token)
        serve.call("runtime.messaging.person.allow", **bot, user_id="42", name="Max", owner=True)
        serve.quit()  # no chat owner has run yet: one start less to wait for
        again = _Serve(*serve.started)
        try:
            again.call("runtime.gateway.attach")
            listed = lambda: again.call("runtime.messaging.bot.list", client_scope=None)["bots"][0]  # noqa: E731
            assert listed()["token"] == "present"
            model.script = [{"text": "hello Max"}]
            if name != "telegram":  # it keeps a message for a bot that is not there yet; these two do not
                wait_until(lambda: listed()["state"] == "running", timeout=60)
            push()
            wait_until(lambda: "hello Max" in str(chat_app.sent), timeout=60)
        finally:
            again.quit()
    finally:
        chat_app.close()
        for made in ("point.pth", "point_at_the_stand_in.py"):
            (site / made).unlink(missing_ok=True)
