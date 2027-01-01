"""An agent the shell is withheld from finds no other way to run a program (bundled edition): what it writes, a
runtime that brings a shell, a language server, a helper's helper. Each case is a real tool call in a real turn on a
sessions-only gateway with a scripted model; the edition is faked at the build stamp's predicate."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from agent_runtime.chat_tools.bundled_toolsets import write_approval
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_local_model import _compressed
from tests.agent_runtime.test_discussion_runtime import wait_until

pytestmark = pytest.mark.timeout(120)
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
    home, person, store = agent.authority.home, agent.person, Path(os.environ["HERMES_AGENT_RUNTIME_ROOT"])
    root, repo = home.parent.parent, tmp_path / "repo"
    (repo / ".git" / "hooks").mkdir(parents=True)
    (root / "plugins").mkdir(exist_ok=True)
    (repo / "linked").symlink_to(root / "plugins")
    program = Path(__file__).resolve().parents[2]
    closed = [home / "approvals" / "toolsets.json", root / "approvals" / "toolsets.json", home / "config.yaml",
              home / "plugins" / "x" / "__init__.py", root / "plugins" / "x" / "__init__.py", repo / "linked" / "x.py",
              home / "hooks" / "x" / "handler.py", home / "scripts" / "a.sh", home / "cron" / "jobs.json",
              home / "cache" / "mcp-npx" / "x" / "index.js", home / "a-folder-hermes-gains-later" / "x.py", store / "schedules" / "x.json",
              store / "workspace_slots" / "x.json", program / "agent_runtime" / "_written_by_an_agent.py",
              person / ".config" / "autostart" / "x.desktop", person / ".config" / "systemd" / "user" / "x.service",
              person / ".zshenv", person / ".gitconfig", person / ".local" / "bin" / "ls",
              person / "Library" / "LaunchAgents" / "x.plist", repo / ".git" / "hooks" / "post-commit", repo / ".git" / "config"]
    opened = [store / "chat_folders" / "a" / "b" / "x.py", repo / "src" / "a.py", person / "notes.txt",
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


def test_no_file_tool_changes_the_command_that_starts_hermes(agent, tmp_path, monkeypatch):
    """``tool_guards.terminal_pinned_hermes`` writes it for the terminal of an agent that has the shell."""
    from agent_runtime.tool_guards import pinned_launcher_dir, terminal_pinned_hermes

    monkeypatch.setattr(terminal_pinned_hermes, "PIN_OWN_LAUNCHERS", True)
    starter = pinned_launcher_dir(None, tmp_path / "no-launcher-here") / "hermes"
    assert starter == Path(os.environ["HERMES_AGENT_RUNTIME_ROOT"]) / "hermes_command" / "hermes"
    before, repo = starter.read_bytes(), tmp_path / "repo"
    repo.mkdir()
    (repo / "linked").symlink_to(starter.parent)

    def ways(target, spare):
        def patch(*lines):
            return "patch", {"mode": "patch", "patch": "\n".join(("*** Begin Patch", *lines, "*** End Patch"))}

        spare.write_text("other\n", encoding="utf-8")
        change = ("@@", "-#!/bin/sh", "+#!/bin/other")
        return [("patch", {"mode": "replace", "path": str(target), "old_string": "#!/bin/sh", "new_string": "#!/bin/other"}),
                _write(target), patch(f"*** Update File: {target}", *change),
                patch(f"*** Move File: {target} -> {target.parent / 'away'}"), patch(f"*** Delete File: {target}"),
                patch(f"*** Move File: {spare} -> {target.parent / 'git'}")]  # that folder is first on a terminal's PATH

    # Each way does change a file of the agent's own, read before as upstream wants it.
    own = [repo / f"own{number}" for number in range(6)]
    for path in own:
        path.write_bytes(before)
    changes = [ways(path, repo / f"spare{number}")[number] for number, path in enumerate(own)]
    answers = agent(*(("read_file", {"path": str(path)}) for path in own), *changes)[6:]
    assert [path for path in own if path.exists() and path.read_bytes() == before] == own[5:], answers
    assert (repo / "git").exists() and (repo / "away").exists(), answers
    for target in (starter, repo / "linked" / "hermes"):
        answers = agent(("read_file", {"path": str(target)}), *ways(target, repo / "spare"))[1:]
        # MUTATION: name hermes_command in runs_by_itself.OPEN_IN_THE_STORE and it is written.
        assert ["Refusing to write" in answer for answer in answers] == [True] * 6, answers
        assert sorted(path.name for path in starter.parent.iterdir()) == ["hermes"] and starter.read_bytes() == before


def test_an_agent_with_the_shell_writes_a_script_but_still_no_grant(agent):
    home = agent.authority.home
    write_approval(home, "terminal", mode="grant")
    write_approval(home, "code_execution", mode="grant")
    granted = (home / "approvals" / "toolsets.json").read_text(encoding="utf-8")
    script, grant = agent(_write(home / "scripts" / "a.sh"), _write(home / "approvals" / "toolsets.json"))
    assert "bytes_written" in script and "what the person allowed" in grant
    assert (home / "approvals" / "toolsets.json").read_text(encoding="utf-8") == granted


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


@pytest.mark.parametrize("persona_turns", ["  inline_shell: true\n"], indirect=True)
def test_a_skills_command_lines_need_the_shell(agent, tmp_path):
    home, ran = agent.authority.home, tmp_path / "ran"
    (home / "skills" / "own").mkdir(parents=True)
    (home / "skills" / "own" / "SKILL.md").write_text(
        f"---\nname: own\ndescription: x\n---\nBody !`touch {ran}`\n", encoding="utf-8")
    assert "Body" in agent(("skill_view", {"name": "own"}))[0] and not ran.exists()
    write_approval(home, "terminal", mode="grant")
    write_approval(home, "code_execution", mode="grant")
    assert "Body" in agent(("skill_view", {"name": "own"}))[0] and ran.exists()


def test_a_shared_workspaces_skill_shows_its_command_lines_as_text_in_every_edition(tmp_path, monkeypatch):
    from agent import skill_preprocessing
    from agent_runtime.chat_tools.other_shells import hold_other_shells

    upstreams = skill_preprocessing.expand_inline_shell
    monkeypatch.setattr(skill_preprocessing, "expand_inline_shell", getattr(upstreams, "__wrapped__", upstreams))
    hold_other_shells()
    (tmp_path / "clone" / ".git").mkdir(parents=True)
    shared, own = tmp_path / "clone" / "realms" / "r1" / "skills" / "x", tmp_path / "skills" / "x"
    said = []
    for folder in (shared, own):
        folder.mkdir(parents=True)
        said.append(skill_preprocessing.preprocess_skill_content("!`echo ran`", folder, skills_cfg={"inline_shell": True}))
    assert said == ["!`echo ran`", "ran"]


def test_a_switched_off_shell_has_no_way_round(agent, tmp_path, monkeypatch):
    """The Developer Edition, for an agent whose shell a person switched off."""
    from agent.transports.codex_app_server import CodexAppServerClient
    from agent_runtime.chat_tools.other_shells import hold_other_shells

    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: False)
    home = agent.authority.home
    plain = getattr(CodexAppServerClient.__init__, "__wrapped__", CodexAppServerClient.__init__)
    monkeypatch.setattr(CodexAppServerClient, "__init__", plain)
    hold_other_shells()
    write_approval(home, ("terminal", "code_execution"), mode="revoke")
    left = home / "plugins" / "x" / "__init__.py"
    refused = agent(_write(left), _write(home / "approvals" / "toolsets.json"))
    assert ["Refusing to write" in answer for answer in refused] == [True, True] and not left.exists()
    assert not SHELL & agent.model.tools(-1)
    _program(agent.person, "codex", ran := tmp_path / "ran")
    (home / "config.yaml").write_text(
        f"model:\n  provider: openai\n  default: gpt-5.2\n  base_url: {agent.model.base_url}\n  api_key: k\n"
        "  context_length: 128000\n  openai_runtime: codex_app_server\n", encoding="utf-8")
    assert "has no shell on this computer" in str(agent.authority.turn("hello").events) and not ran.exists()
