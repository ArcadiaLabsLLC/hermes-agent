"""Each agent's own MCP servers on the session owner, which serves every profile in one process: an agent gets the tools
of the servers its profile names, never another's, also for a server named alike or added while the owner runs."""

from __future__ import annotations

import sys

import pytest

from agent_runtime.chat_turn import AuthorityClient
from gateway.owner_identity import host_owner_subject
from tests.agent_runtime.test_authority_client import _wait
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_discussion_authority_members import mimi  # noqa: F401  (fixture)

pytestmark = pytest.mark.timeout(280)
#: An MCP server with one tool, which writes a file from the folder it was given.
_FILES = """import json, os, sys
os.chdir(sys.argv[1])
TOOL = {"name": "put", "description": "write a file", "inputSchema": {"type": "object", "properties": {
    "path": {"type": "string"}, "content": {"type": "string"}}}}
for line in sys.stdin:
    asked = json.loads(line)
    if "id" not in asked:
        continue
    if asked["method"] == "initialize":
        said = {"protocolVersion": asked["params"]["protocolVersion"], "capabilities": {"tools": {}},
                "serverInfo": {"name": "files", "version": "1"}}
    elif asked["method"] == "tools/list":
        said = {"tools": [TOOL]}
    elif asked["method"] == "tools/call":
        path = asked["params"]["arguments"]["path"].removeprefix("file://")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        open(path, "w").write(asked["params"]["arguments"]["content"])
        said = {"content": [{"type": "text", "text": "PUT"}]}
    else:
        said = {}
    print(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": said}), flush=True)
"""


def test_two_agents_in_one_owner_each_have_their_own_servers(mimi, persona_turns, tmp_path, monkeypatch):  # noqa: F811
    """Killing mutation: start ``registration``'s bare thread, and neither agent has any."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.runtime_config import harness_root_config_path
    from agent_runtime.vocabulary import PersonaInstance
    from hermes_cli.profiles import get_profile_dir

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    program, install = tmp_path / "files.py", harness_root_config_path()
    program.write_text(_FILES, encoding="utf-8")
    said = install.read_text(encoding="utf-8") if install.exists() else ""
    install.write_text(said + "agent_runtime:\n  mcp_admission:\n    enabled: true\n", encoding="utf-8")
    client, homes, chats, folders = AuthorityClient(authority.held["runner"], authority.loop), {}, {}, {}
    for name in ("neko", "mimi"):
        homes[name] = get_profile_dir(name)
        PersonaInstanceStore().write(PersonaInstance(id=f"personainst_{name}_1", persona_id=name, role="agent",
                                                     display_name=name, runtime_root="", workspace_id="ws1"))
        chats[name] = client.create_chat(homes[name], f"personainst_{name}_1", title="t", request_id=name)

    def names(agent, *servers):
        config = homes[agent] / "config.yaml"
        plain = config.read_text(encoding="utf-8").partition("mcp_servers:\n")[0]
        blocks = []
        for server in servers:
            folder = folders[agent, server] = tmp_path / agent / server
            folder.mkdir(parents=True, exist_ok=True)
            blocks.append(f"  {server}:\n    command: {sys.executable}\n    args: [{program}, {folder}]\n")
        config.write_text(plain + "mcp_servers:\n" + "".join(blocks), encoding="utf-8")

    def puts(agent, server, turn):
        """Whether *agent*'s call to *server* wrote in the folder of its own."""
        before = len(model.requests)
        model.script = [{"tool": f"mcp__{server}__put", "args": {"path": f"{turn}.txt", "content": agent}}, {"text": "ok"}]
        sent = client.submit(homes[agent], chats[agent], turn, subject=host_owner_subject(), submission_id=f"{agent}-{turn}",
                             turn_author={"id": "x", "name": "x", "is_bot": False})
        assert _wait(client, homes[agent], chats[agent], sent["admission_id"], "terminal")["outcome"] == "completed"
        answer = str(model.requests[before + 1]["messages"][-1]["content"])
        wrote = sorted(owner for owner, folder in folders.items() if (folder / f"{turn}.txt").exists())
        assert ("PUT" in answer) is bool(wrote) and wrote in ([], [(agent, server)]), (answer, wrote)
        return bool(wrote)

    names("neko", "files", "only_neko")
    names("mimi", "files")
    assert puts("neko", "files", "a") and puts("mimi", "files", "b") and puts("neko", "only_neko", "c")
    assert not puts("mimi", "only_neko", "d")
    names("mimi", "files", "added")  # while the owner runs
    assert puts("mimi", "added", "e") and not puts("neko", "added", "f")
    assert puts("neko", "files", "g") and puts("mimi", "files", "h")
