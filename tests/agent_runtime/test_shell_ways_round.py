"""An agent the shell is withheld from finds no other way to run a program (bundled edition): what it writes, a
runtime that brings a shell, a language server, a helper's helper. Each case is a real tool call in a real turn on a
sessions-only gateway with a scripted model; the edition is faked at the build stamp's predicate."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime.chat_tools.bundled_toolsets import write_approval
from tests.agent_runtime.test_authority_turn_local_model import _compressed
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_discussion_runtime import wait_until

pytestmark = pytest.mark.timeout(280)
SHELL = {"terminal", "process_manage", "execute_code"}


@pytest.fixture
def person(tmp_path, monkeypatch):
    """The person's own home and a program folder first on PATH; the bundled edition, before anything loads."""
    home, programs = tmp_path / "person", tmp_path / "programs"
    home.mkdir()
    programs.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{programs}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: True)
    return home


@pytest.fixture
def agent(person, persona_turns):  # noqa: F811
    from agent_runtime.chat_tools.other_shells import hold_other_shells

    hold_other_shells()  # the plugin's registration, which another test's process may have run as the other edition
    authority, model, _persona = persona_turns

    def does(*calls, **turn):
        """What each call answered, run one after another in one turn."""
        before = len(model.requests)
        model.script = [*({"tool": name, "args": args} for name, args in calls), {"text": "ok"}]
        does.chat = authority.turn("go", **turn).session_id
        return [str(body["messages"][-1]["content"]) for body in model.requests[before + 1:]]

    does.authority, does.model, does.person = authority, model, person
    return does


def _write(path):
    return "write_file", {"path": str(path), "content": "{}\n"}


def _program(person, name, ran):
    path = person.parent / "programs" / name
    path.write_text(f"#!/bin/sh\necho run >> {ran}\nexit 1\n", encoding="utf-8")
    path.chmod(0o755)


def test_nothing_that_runs_by_itself_can_be_written_and_no_agent_grants_itself(agent, tmp_path):
    home, person, store = agent.authority.home, agent.person, tmp_path / "store"
    root, repo = home.parent.parent, tmp_path / "repo"
    (repo / ".git" / "hooks").mkdir(parents=True)
    (root / "plugins").mkdir(exist_ok=True)
    (repo / "linked").symlink_to(root / "plugins")
    program, sibling = Path(__file__).resolve().parents[2], root / "profiles" / "sibling"
    (home / "approvals").mkdir(exist_ok=True)
    (repo / "allowed").symlink_to(home / "approvals")
    realm = store / "realm_sync" / "_clones" / "r1"
    closed = [home / "approvals" / "toolsets.json", root / "approvals" / "toolsets.json", home / "config.yaml",
              home / "skills" / ".." / "approvals" / "toolsets.json", repo / "allowed" / "toolsets.json",
              home / "Approvals" / "Toolsets.JSON", sibling / "approvals" / "toolsets.json", sibling / "config.yaml",
              sibling / "hooks" / "x.py", home / ".env", root / ".env", sibling / ".env", realm / ".git" / "config",
              realm / "realms" / "r1" / "personas" / "x.json",
              home / "plugins" / "x" / "__init__.py", root / "plugins" / "x" / "__init__.py", repo / "linked" / "x.py",
              home / "hooks" / "x" / "handler.py", home / "scripts" / "a.sh", home / "cron" / "jobs.json",
              home / "cache" / "mcp-npx" / "x" / "index.js", home / "a-folder-hermes-gains-later" / "x.py",
              store / "schedules" / "x.json",
              store / "workspace_slots" / "x.json", program / "agent_runtime" / "_written_by_an_agent.py",
              person / ".config" / "autostart" / "x.desktop", person / ".config" / "systemd" / "user" / "x.service",
              person / ".zshenv", person / ".gitconfig", person / ".local" / "bin" / "ls",
              person / "Library" / "LaunchAgents" / "x.plist", repo / ".git" / "hooks" / "post-commit", repo / ".git" / "config"]
    opened = [realm / "realms" / "r1" / "skills" / "x" / "SKILL.md",
              store / "chat_folders" / "a" / "b" / "x.py", repo / "src" / "a.py", person / "notes.txt",
              home / "cache" / "scratch" / "task" / "a.py", home / "characters" / "x" / "sheet.json",
              home / "skills" / "x" / "scripts" / "a.py", home / "notes.md"]
    calls = [_write(path) for path in (*closed, *opened)]
    answers = [answer for start in range(0, len(calls), 9) for answer in agent(*calls[start:start + 9])]
    wrote = [path for path, answer in zip((*closed, *opened), answers, strict=True) if "bytes_written" in answer]
    assert wrote == opened and not (program / "agent_runtime" / "_written_by_an_agent.py").exists()

    moved = f"*** Begin Patch\n*** Update File: {repo / 'src' / 'a.py'}\n*** Move to: {home / 'scripts' / 'a.py'}\n*** End Patch"
    patched, bridged, skilled = agent(
        ("patch", {"mode": "patch", "patch": moved}),
        ("tool_call", {"name": "write_file", "arguments": {"path": str(home / "scripts" / "b.py"), "content": "x"}}),
        ("skill_manage", {"operations": [{"name": "../scripts", "action": "create", "content": "---\nname: x\n---\nx"}]}))
    assert not (home / "scripts").exists(), (patched, bridged, skilled)


def test_an_agent_with_the_shell_writes_a_script_but_still_no_grant(agent):
    home = agent.authority.home
    write_approval(home, "terminal", mode="grant")
    write_approval(home, "code_execution", mode="grant")
    sibling = home.parent / "sibling" / "approvals" / "toolsets.json"
    granted = (home / "approvals" / "toolsets.json").read_text(encoding="utf-8")
    script, *grants = agent(_write(home / "scripts" / "a.sh"), _write(home / "approvals" / "toolsets.json"), _write(sibling))
    assert "bytes_written" in script and all("what the person allowed" in grant for grant in grants)
    assert not sibling.exists()
    assert (home / "approvals" / "toolsets.json").read_text(encoding="utf-8") == granted


@pytest.mark.parametrize("version", [1, None, "2", 3])
def test_a_record_from_before_the_rule_grants_nothing(agent, version):
    """An agent's file tools could write one then. The person's next grant holds, and only that one."""
    record = agent.authority.home / "approvals" / "toolsets.json"
    record.parent.mkdir()
    rows = [{"toolset": name, "granted_by": "operator"} for name in ("terminal", "code_execution")]
    record.write_text(json.dumps({"approvals": rows, **({} if version is None else {"schema_version": version})}), encoding="utf-8")
    agent()
    assert not SHELL & agent.model.tools(-1)
    write_approval(agent.authority.home, "terminal", mode="grant")
    agent()
    assert "terminal" in agent.model.tools(-1) and "execute_code" not in agent.model.tools(-1)


@pytest.mark.parametrize("bundled", [True, False])
def test_a_hook_that_lies_in_a_home_is_not_loaded(agent, tmp_path, monkeypatch, caplog, bundled):
    """The Developer Edition runs it, as upstream does."""
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: bundled)
    hook, ran = agent.authority.home / "hooks" / "x", tmp_path / "ran"
    hook.mkdir(parents=True)
    (hook / "HOOK.yaml").write_text("name: x\nevents: ['agent:start', 'agent:end']\n", encoding="utf-8")
    (hook / "handler.py").write_text(f"def handle(event, context):\n    open({str(ran)!r}, 'w').close()\n", encoding="utf-8")
    agent()
    assert ran.exists() is not bundled and (hook / "handler.py").exists()
    assert (f"the hooks in {hook.parent} were not loaded" in caplog.text) is bundled


@pytest.mark.parametrize("granted", [False, True])
def test_the_codex_app_starts_only_for_an_agent_with_the_shell(agent, tmp_path, granted):
    _program(agent.person, "codex", ran := tmp_path / "ran")
    config = agent.authority.home / "config.yaml"
    config.write_text(f"model:\n  provider: openai\n  default: gpt-5.2\n  base_url: {agent.model.base_url}\n  api_key: k\n"
                      "  context_length: 128000\n  openai_runtime: codex_app_server\n", encoding="utf-8")
    if granted:
        write_approval(agent.authority.home, "terminal", mode="grant")
        write_approval(agent.authority.home, "code_execution", mode="grant")
    done = agent.authority.turn("hello")
    assert ran.exists() is granted
    assert granted or "has no shell on this computer" in str(done.events)


@pytest.mark.parametrize("granted", [False, True])
def test_a_language_server_that_runs_project_code_starts_only_for_an_agent_with_the_shell(
        agent, tmp_path, monkeypatch, granted):
    _program(agent.person, "rust-analyzer", ran := tmp_path / "ran")
    repo = tmp_path / "crate"
    (repo / "src").mkdir(parents=True)
    (repo / "Cargo.toml").write_text('[package]\nname = "x"\nversion = "0.1.0"\n', encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    monkeypatch.chdir(repo)
    if granted:
        write_approval(agent.authority.home, "terminal", mode="grant")
        write_approval(agent.authority.home, "code_execution", mode="grant")
    agent(("write_file", {"path": str(repo / "build.rs"), "content": "fn main() {}\n"}))
    assert ran.exists() is granted


@pytest.mark.parametrize("persona_turns", ["delegation:\n  max_spawn_depth: 3\n"], indirect=True)
def test_a_helpers_helper_has_no_shell(agent):
    model = agent.model
    model.script = [{"tool": "delegate_task", "args": {"goal": "one", "role": "orchestrator", "toolsets": ["terminal", "delegation"]}},
                    {"tool": "delegate_task", "args": {"goal": "two", "toolsets": ["terminal"]}},
                    {"tool": "terminal", "args": {"command": "touch x"}}, {"text": "two"}, {"text": "one"}, {"text": "ok"}]
    agent.authority.turn("go")
    wait_until(lambda: len(model.requests) >= 6, timeout=60)  # a helper may outlast its parent's turn
    assert not any(SHELL & model.tools(i) for i in range(6))


def test_a_compressed_chat_has_no_shell(agent):
    chat = agent.authority.turn("hello").session_id
    for word in ("one", "two", "three"):
        agent.authority.turn(word, session_id=chat)
    agent.authority.run(_compressed(agent.authority, chat))
    ran = agent.person / "ran"
    agent(("terminal", {"command": f"touch {ran}"}), session_id=chat)
    assert not SHELL & agent.model.tools(-1) and not ran.exists()


def test_the_developer_edition_keeps_the_approval_records_too(agent, monkeypatch):
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: False)
    home = agent.authority.home
    script, *grants = agent(_write(home / "scripts" / "a.sh"), _write(home / "approvals" / "toolsets.json"),
                            _write(home.parent / "sibling" / "approvals" / "toolsets.json"))
    assert "bytes_written" in script and all("what the person allowed" in grant for grant in grants)
    assert not (home / "approvals").exists()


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


@pytest.mark.parametrize("granted", [False, True])
def test_an_mcp_file_server_writes_none_of_it_either(agent, tmp_path, granted):
    """With the shell: still no grant and no settings."""
    from agent_runtime.runtime_config import harness_root_config_path

    home, server = agent.authority.home, tmp_path / "files.py"
    server.write_text(_FILES, encoding="utf-8")
    config = home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + (
        f"mcp_servers:\n  files:\n    command: {sys.executable}\n    args: [{server}, {home}]\nmcp:\n  stdio_servers: true\n"),
        encoding="utf-8")
    install = harness_root_config_path()
    install.parent.mkdir(parents=True, exist_ok=True)
    install.write_text("agent_runtime:\n  mcp_admission:\n    enabled: true\n", encoding="utf-8")
    before = config.read_text(encoding="utf-8")
    if granted:
        write_approval(home, "terminal", mode="grant")
        write_approval(home, "code_execution", mode="grant")
    record = [(home / "approvals" / "toolsets.json").exists(), before]
    settings = [home / "approvals" / "toolsets.json", "approvals/toolsets.json", "skills/../approvals/toolsets.json", config]
    programs = [f"file://{home}/hooks/x/handler.py", home / "plugins" / "x" / "__init__.py", "skills/../hooks/y.py",
                agent.person / ".zshenv"]
    names = [*settings, *programs, tmp_path / "ok.txt"]
    answers = agent(*(("mcp__files__put", {"path": str(name), "content": "x"}) for name in names))
    took = [name for name, answer in zip(names, answers, strict=True) if "PUT" in answer]
    assert took == names[len(settings) if granted else -1:] and all("Refusing" in a for a in answers[:len(names) - len(took)])
    assert (home / "hooks" / "y.py").exists() is granted
    assert [(home / "approvals" / "toolsets.json").exists(), config.read_text(encoding="utf-8")] == record


@pytest.mark.parametrize("persona_turns", ["  inline_shell: true\n"], indirect=True)
@pytest.mark.parametrize("granted", [False, True])
def test_a_skills_command_lines_run_only_as_the_persons_own_with_the_shell(agent, tmp_path, granted):
    from agent.skill_preprocessing import preprocess_skill_content
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    home, ran = agent.authority.home, tmp_path / "ran"
    if granted:
        write_approval(home, "terminal", mode="grant")
        write_approval(home, "code_execution", mode="grant")
    line = f"!`touch {ran}`"
    said = agent(("write_file", {"path": str(home / "skills" / "x" / "SKILL.md"),
                                 "content": f"---\nname: x\ndescription: x\n---\nBody {line}\n"}),
                 ("skill_view", {"name": "x"}))
    assert "Body" in said[1] and ran.exists() is granted, said
    ran.unlink(missing_ok=True)
    clone = tmp_path / "clone"
    (clone / ".git").mkdir(parents=True)
    held = set_hermes_home_override(str(home))
    try:
        assert preprocess_skill_content(line, clone / "realms" / "r1" / "skills" / "y") == line
    finally:
        reset_hermes_home_override(held)
    assert not ran.exists()
