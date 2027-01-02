"""What Hermes holds in memory, all of it with a name: one command, about six minutes.

    python scripts/memory_report.py --against origin/main     # the report, and what changed since that commit

The gate of a merge from upstream runs it (``scripts/upstream_sync_gate.py``); no other test run does. Both are measured, one
after the other on this computer with this Python. It starts a serve of the tree as Eternia does,
in a folder of its own with a made-up model and a made-up price list, and asks it what Eternia's Insights asks
(``runtime.loaded_code``) at three stops: ready to send, after a first answer, five agents. It reaches no server and no home of
yours. Figures are estimates; those of ``all in memory`` add up to what the system says.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
AGENTS, MB, LARGEST = 5, 1 << 20, 15
#: As large as the real one was on 1 January 2027: 330 providers, 10,979 models, 7.6 MB of text.
PROVIDERS, MODELS = 330, 33


def price_list() -> dict[str, Any]:
    def model(number: int) -> dict[str, Any]:
        return {"id": f"made-up/model-{number}", "name": f"Made-up model {number}", "description": f"Model {number} " + "stands for a real one. " * 4,
                "family": f"family-{number % 90}", "attachment": number % 2 == 0, "reasoning": number % 3 == 0, "temperature": True,
                "tool_call": True, "knowledge": "2026-01", "release_date": f"2026-{number % 12 + 1:02}-01", "last_updated": "2026-12-01",
                "modalities": {"input": ["text", "image"], "output": ["text"]}, "open_weights": False,
                "reasoning_options": [{"type": "effort", "values": ["low", "medium", "high"]}],
                "limit": {"context": 128000 + number % 7, "output": 8192}, "cost": {"input": number % 50 / 10, "output": number % 90 / 10, "cache_read": 0.1}}

    return {f"provider-{at}": {"id": f"provider-{at}", "name": f"Provider {at}", "env": [f"PROVIDER_{at}_KEY"], "api": "https://example.invalid/v1",
                               "models": {f"made-up/model-{number}": model(number) for number in range(at * MODELS, (at + 1) * MODELS)}}
            for at in range(PROVIDERS)}


class Hermes:
    """One of our own: a scratch home, a made-up model, no server."""

    def __init__(self, box: Path, root: Path | None = None) -> None:
        self.root = root or ROOT
        self.box, self.home, self.base = box, box / "home", box / "home" / "profiles" / "base"
        for folder in (self.base, box / "runtime", box / "tmp"):
            folder.mkdir(parents=True)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        self.model = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "desktop_rig" / "fake_provider.py"), str(port), str(box / "asked.jsonl")])
        self.config = {"model": {"provider": "custom", "base_url": f"http://127.0.0.1:{port}/v1", "default": "fake-model", "api_key": "made-up",
                                 "context_length": 128000}}
        self.env = {**{name: os.environ[name] for name in ("PATH", "LANG", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT") if name in os.environ},
                    # Windows knows a person's folders by these; without the first it knows no home at all.
                    "USERPROFILE": str(self.home), "HOMEDRIVE": self.home.drive, "HOMEPATH": str(self.home)[len(self.home.drive):],
                    "TEMP": str(box / "tmp"), "TMP": str(box / "tmp"),
                    "HOME": str(self.home), "XDG_DATA_HOME": str(self.home), "LOCALAPPDATA": str(box / "local"), "APPDATA": str(box / "local"),
                    "TMPDIR": str(box / "tmp"), "HERMES_HOME": str(self.base), "HERMES_HEAD_HOME": str(self.base),
                    "ETERNIA_HERMES_ROOT": str(self.home), "HERMES_AGENT_RUNTIME_ROOT": str(box / "runtime"), "HERMES_LAUNCHER_SPAWNED": "1",
                    "HERMES_SESSION_OWNER_CHATS": "1", "HERMES_DISABLE_LAZY_INSTALLS": "1", "PYTHONPATH": str(root),
                    "http_proxy": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9", "no_proxy": "127.0.0.1,localhost"}
        prices = json.dumps(price_list())
        for home in (self.home, self.base):
            (home / "models_dev_cache.json").write_text(prices, encoding="utf-8")
        self.serve: subprocess.Popen | None = None
        self.asked, self.placed = 0, []

    def configure(self) -> None:
        for home in (self.home, *(each for each in (self.home / "profiles").iterdir() if each.is_dir())):
            file = home / "config.yaml"
            before = json.loads(self._as_json(file)) if file.exists() else {}
            file.write_text(json.dumps({**before, **self.config}), encoding="utf-8")

    @staticmethod
    def _as_json(file: Path) -> str:
        from hermes_yaml import safe_load

        return json.dumps(safe_load(file.read_text(encoding="utf-8-sig")) or {})

    def start(self) -> None:
        self.configure()
        hermes = [sys.executable, "-m", "hermes_cli.main", "harness"]
        subprocess.run([*hermes, "init", "--json"], cwd=self.root, env=self.env, check=True, capture_output=True, timeout=120)
        # That was the first launch since this tree changed, which takes away what was compiled. Who compiles while it loads keeps
        # some 25 MB of that until it ends (measured): not what is asked here.
        packages = sorted(str(folder.parent) for folder in self.root.glob("*/__init__.py") if folder.parent.name != "tests")
        for what in (["-j", "0", *packages], ["-l", "."]):
            subprocess.run([sys.executable, "-m", "compileall", "-q", *what], cwd=self.root, check=False, capture_output=True, timeout=600)
        self.configure()
        self.launch()

    def launch(self) -> None:
        """The serve, and a line to it."""

        with (self.box / "serve.log").open("ab") as log:
            self.serve = subprocess.Popen([sys.executable, "-m", "hermes_cli.main", "harness", "serve", "--ndjson", "--service"], cwd=self.root,
                                          env=self.env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        until = time.monotonic() + 120
        while not (port := self._port()):
            if self.serve.poll() is not None or time.monotonic() > until:
                raise SystemExit("the serve did not start:\n" + (self.box / "serve.log").read_text(encoding="utf-8-sig", errors="replace")[-2000:])
            time.sleep(0.2)
        from agent_runtime.serve.socket.serve_socket import ServeSocketClient

        token = next((self.box / "runtime").rglob("serve_auth_token")).read_text(encoding="utf-8-sig").strip()
        for _ in range(2):  # the first may meet the serve's own word of its start
            self.line = ServeSocketClient("127.0.0.1", port, timeout_seconds=120)
            self.line.connect()
            if (hello := self.line.hello(token=token, client="eternia-launcher-local-console")).get("event") == "hello_ok":
                return
        raise SystemExit(f"the serve did not let us in: {hello}")

    def _port(self) -> int | None:
        """Of the serve that was started just now. On Windows an environment's python.exe starts the real one and waits: the
        row has that one's number, and names who started it."""

        for row in (self.box / "runtime" / "serve_instances").glob("*.json"):
            try:
                said = json.loads(row.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if self.serve.pid in (said.get("pid"), said.get("starter_pid")):
                return said.get("port") or (said.get("socket") or {}).get("port")
        return None

    def ask(self, method: str, **params: Any) -> dict[str, Any]:
        self.asked += 1
        self.line.send({"jsonrpc": "2.0", "id": self.asked, "method": method, "params": params})
        while (frame := self.line.read_frame()) is not None:
            if frame.get("id") == self.asked and "error" in frame:
                raise SystemExit(f"{method}: {frame['error']}")
            if frame.get("id") == self.asked and "result" in frame:
                return frame["result"]
        raise SystemExit(f"{method}: the serve hung up")

    def agents(self, count: int) -> None:
        workspace = getattr(self, "workspace", None) or self.ask("runtime.workspace.create", name="Report", idempotency_key=uuid.uuid4().hex)["id"]
        self.workspace = workspace
        install = self.ask("runtime.agent.directory")["install_id"]
        while len(self.placed) < count:
            self.placed.append(self.ask("runtime.agent.create", persona_id="base", workspace_id=workspace, display_name=f"Agent {len(self.placed) + 1}",
                                        install_id=install, request_id=str(uuid.uuid4()), client_scope="a" * 64))
        self.configure()

    def stop(self) -> None:
        for program in (self.serve, self.model):
            if program is not None:
                end(program)


def end(program: subprocess.Popen) -> None:
    """*program* and all that it started, nobody else's: each is known by its number and when it began."""

    import psutil

    try:
        own = psutil.Process(program.pid)
        below = own.children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for each in (own, *(below if sys.platform == "win32" else ())):  # elsewhere it ends its own first
        with contextlib.suppress(psutil.NoSuchProcess):
            each.terminate()
    for each in psutil.wait_procs([own, *below], timeout=20)[1]:
        with contextlib.suppress(psutil.NoSuchProcess):
            each.kill()


async def measured(hermes: Hermes) -> dict[str, Any]:
    from websockets.asyncio.client import connect

    from hermes_cli.gateway_client import GatewayClient

    stops = {}

    async def stop(name: str, after: float) -> None:
        await asyncio.sleep(after)
        stops[name] = summed((await asyncio.to_thread(hermes.ask, "runtime.loaded_code"))["processes"][0]["kept"])

    hermes.agents(1)
    hermes.ask("runtime.provider.models", catalog_ids=["provider-1"])  # the price list comes in when Eternia shows models
    door = hermes.ask("runtime.gateway.attach")
    async with connect(door["url"], subprotocols=["hermes-gateway-v1", "hermes-gateway-ticket." + door["ticket"]], max_size=None, proxy=None) as line:
        async with GatewayClient(line) as gateway:
            await gateway.rpc("plugin.eternia-harness.chat_owner.acting", client_scope="a" * 64)
            await stop("ready to send", 10)
            await answer(gateway, hermes.placed[0])
            await stop("after a first answer", 5)
            await asyncio.to_thread(hermes.agents, AGENTS)
            for agent in hermes.placed[1:]:
                await answer(gateway, agent)
            await stop(f"{AGENTS} agents", 5)
    return stops


async def answer(gateway: Any, agent: dict[str, Any]) -> None:
    profile = agent.get("profile") or agent["persona_id"].replace("_", "-")
    for left in range(60, 0, -1):
        try:
            chat = await gateway.rpc("session.create", source="gui", follow_profile_config=True, request_id=str(uuid.uuid4()), profile=profile, _timeout=120)
            break
        except Exception as error:
            if "profile_mismatch" not in str(error) or left == 1:  # a new agent's place is not open yet
                raise
            await asyncio.sleep(1)
    await gateway.rpc("plugin.eternia-harness.chat_owner.stamp", session_id=chat["session_id"], persona_instance_id=agent["persona_instance_id"],
                      client_scope="a" * 64, profile=profile)
    await gateway.rpc("prompt.submit", session_id=chat["session_id"], profile=profile, text="hello", submission_id=str(uuid.uuid4()), attachments=None, _timeout=120)
    async with asyncio.timeout(120):
        while True:
            event = await gateway.events.get()
            if isinstance(event, Exception):
                raise event
            said = event.get("params") or {}
            if said.get("session_id") == chat["session_id"] and said.get("type") in ("message.complete", "error"):
                if said["type"] == "error":
                    raise SystemExit(f"no answer: {said}")
                return


def summed(kept: dict[str, Any]) -> dict[str, dict[str, int]]:
    """Bytes by name, in groups."""

    agents: dict[str, int] = {}
    for agent in kept["agents"]:
        for kind, weight in agent["estimated"].items():
            agents[kind] = agents.get(kind, 0) + weight
    for name in ("agents", "built"):
        if kept["counts"][name] is None:
            print("Insights no longer counts the agents; what they hold is counted under the names it has (agent_runtime/observability/kept_memory.py).")
    groups = {"whose code it is": kept["code"], "packages": {name: weight for name, _, weight in kept["packages"]},
              "largest lists": {each["name"]: each["estimated"] for each in kept["lists"]},
              "loaded more than once": {each["name"]: each["estimated"] for each in kept["copies"]}, "the agents themselves": agents}
    everything = dict(kept["memory"] or {"its own": kept["private"]})
    named = sum(sum(groups[name].values()) for name in groups if name != "packages")
    if "objects" in everything:
        libraries = kept["libraries"] or 0
        everything |= {"in use, named below": named, "in use by libraries, databases above all": libraries,
                       "in use, without a name": everything.pop("objects") - named - libraries}
    return {"all in memory": everything, **groups}


def told(stops: dict[str, Any], before: dict[str, Any] | None, against: str = "") -> None:
    """What changed stands last: who runs this among other checks sees the end of it."""

    names = list(stops)
    print(f"\n{'MB':60}" + "".join(f"{name:>22}" for name in names))
    for group in stops[names[-1]]:
        rows = {name: [stops[stop][group].get(name, 0) for stop in names] for name in {each for stop in names for each in stops[stop][group]}}
        total = [sum(each) for each in zip(*rows.values(), strict=True)] if rows else [0] * len(names)
        print(f"\n{group + (', the largest' if len(rows) > LARGEST else ''):60}" + "".join(f"{each / MB:22.1f}" for each in total))
        for name, sizes in sorted(rows.items(), key=lambda row: -row[1][-1])[:LARGEST]:
            print(f"  {name[:57]:58}" + "".join(f"{size / MB:22.1f}" for size in sizes))
    if before:
        changed = [(now - was, stop, group, name) for stop in names for group, rows in stops[stop].items()
                   for name in rows.keys() | before.get(stop, {}).get(group, {}).keys()
                   if abs((now := rows.get(name, 0)) - (was := before.get(stop, {}).get(group, {}).get(name, 0))) >= MB]
        print(f"\nWhat changed in memory by 1 MB or more since {against}:" if changed else f"\nNothing changed in memory by 1 MB since {against}.")
        for more, stop, group, name in sorted(changed, key=lambda each: -abs(each[0])):
            print(f"  {more / MB:+7.1f} MB  {name}  ({group}, {stop})")


def measured_in(root: Path) -> dict[str, Any]:
    box, hermes = Path(tempfile.mkdtemp(prefix="hermes-memory-report-")), None
    try:
        hermes = Hermes(box, root)
        hermes.start()
        return asyncio.run(measured(hermes))
    finally:
        if hermes is not None:
            hermes.stop()
        shutil.rmtree(box, ignore_errors=True)


def measured_at(commit: str) -> dict[str, Any]:
    """The same of *commit*, in a tree of its own that goes again."""

    git = ["git", "-C", str(ROOT), "worktree"]
    with tempfile.TemporaryDirectory(prefix="hermes-memory-report-tree-") as place:
        tree = Path(place) / "tree"
        subprocess.run([*git, "add", "--detach", str(tree), commit], check=True, capture_output=True, timeout=300)
        try:
            return measured_in(tree)
        finally:
            subprocess.run([*git, "remove", "--force", str(tree)], check=False, capture_output=True, timeout=300)


def main() -> None:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--against", metavar="COMMIT", help="measure this commit too, and say what changed since")
    against = options.parse_args().against
    sys.path.insert(0, str(ROOT))
    began = time.monotonic()
    before = measured_at(against) if against else None
    told(measured_in(ROOT), before, against)
    print(f"\nIt took {time.monotonic() - began:.0f} s.")


if __name__ == "__main__":
    main()
