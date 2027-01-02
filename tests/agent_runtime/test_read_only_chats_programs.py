"""A read-only chat starts no program on the side: a skill's command lines, a model that is a program with tools of its
own. Real turns on a sessions-only gateway with a scripted model; each program notes that it ran."""

from __future__ import annotations

import os
import re
import shutil
import sys
import textwrap

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.fakes.providers import fake_acp_agent as acp

pytestmark = pytest.mark.timeout(120)
READS = [False, True]


def _put_on(persona, read_only):
    """A turn's ``before``: the chat on ``read_only`` (or the mode it names), or as the install has it."""
    from agent_runtime.chat_tools import ChatToolPermissionStore

    def put(session_id):
        if read_only:
            mode = "read_only" if read_only is True else read_only
            ChatToolPermissionStore().set(persona_id=persona.id, session_id=session_id, mode=mode, reason="test")

    return put


@pytest.mark.parametrize("persona_turns", ["  inline_shell: true\n"], indirect=True)
@pytest.mark.parametrize("read_only", READS)
def test_a_skills_command_lines_are_text_in_a_read_only_chat(persona_turns, tmp_path, read_only):  # noqa: F811
    """Opened by the agent, loaded in front of each message, typed by a person, lent by a schedule."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.install_roots import get_shared_skills_dir
    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.work import PersonaTurnExecutor, RowRef
    from agent_runtime.work.boards.work_store.executor import Assignment
    from agent_runtime.work.boards.work_store.models import Brief
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, persona = persona_turns
    ran = tmp_path / "ran"

    def skill(name, more=""):
        folder = get_shared_skills_dir() / name
        folder.mkdir(parents=True, exist_ok=True)  # the file's tests share the install
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: x\n{more}---\nBody !`echo {name} >> {ran}; echo it-ran`\n",
                                         encoding="utf-8")

    for name in ("opened", "typed", "lent"):
        skill(name)
    skill("carried", "metadata:\n  hermes:\n    surfaces: [mission_chat]\n    modes: [standard]\n    load_policy: required_preload\n")
    held = AgentStore().get(persona.id)
    held.skills = ["local/carried"]
    AgentStore().save(held)
    model.script = [{"tool": "skill_view", "args": {"name": "opened"}}, {"text": "ok"}]
    chat = authority.turn(before=_put_on(persona, read_only)).session_id
    assert "Body" in str(model.requests[-1]["messages"][-1]["content"])

    async def type_it():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=chat)
        return await rpc("command.dispatch", session_id=chat, name="typed", arg="go")

    assert "Body" in authority.run(type_it())["message"]
    client, agent, turns = AuthorityClient(authority.held["runner"], authority.loop), mint_instance(persona).id, PersonaTurnExecutor()

    def lend(request_id, **skills):
        brief = Brief(title="Look", objective="Look")
        return turns.submit_from(client, Assignment((RowRef("repo", "q.md", "RT-1"),), agent, brief, request_id, **skills), {})

    _put_on(persona, read_only)(lend("first").root_session_id)
    lend("second", skills=("lent",))
    assert set(ran.read_text(encoding="utf-8").split() if ran.exists() else ()) == (
        set() if read_only else {"carried", "opened", "typed", "lent"})


@pytest.mark.parametrize("read_only", [*READS, "talk_only"])
def test_a_read_only_chat_is_not_answered_by_a_program_with_its_own_tools(persona_turns, tmp_path, monkeypatch, read_only):  # noqa: F811
    authority, model, persona = persona_turns
    config = authority.home / "config.yaml"
    acp.install_provider_plugin(authority.home)
    program = acp.AcpFake(tmp_path / "acp", [[acp.message("from the program"), acp.result()]] * 3)
    for name, value in program.env().items():
        monkeypatch.setenv(name, value)
    config.write_text(f"model:\n  provider: {acp.PROVIDER}\n  default: {acp.PLACEHOLDER_MODEL}\n  context_length: 128000\n",
                      encoding="utf-8")
    done = authority.turn(before=_put_on(persona, read_only))
    assert bool(program.pids()) is not bool(read_only)
    assert ("model_has_own_tools" in str(done.events)) is bool(read_only)

    codex, ran = tmp_path / "bin" / "codex", tmp_path / "ran"
    codex.parent.mkdir()
    codex.write_text(f"#!/bin/sh\necho run >> {ran}\nexit 1\n", encoding="utf-8")
    codex.chmod(0o755)
    monkeypatch.setenv("PATH", f"{codex.parent}{os.pathsep}{os.environ['PATH']}")
    config.write_text(f"model:\n  provider: openai\n  default: gpt-5.2\n  base_url: {model.base_url}\n  api_key: k\n"
                      "  context_length: 128000\n  openai_runtime: codex_app_server\n", encoding="utf-8")
    done = authority.turn(before=_put_on(persona, read_only))
    assert ran.exists() is not bool(read_only)
    assert ("model_has_own_tools" in str(done.events)) is bool(read_only)


@pytest.mark.parametrize(("read_only", "added"), [(False, "before"), (True, "before"), (False, "during"), (True, "during")])
def test_a_fallback_that_is_a_program_answers_no_read_only_chat(persona_turns, tmp_path, monkeypatch, read_only, added):  # noqa: F811
    """Its plugin loads the program's client only when it makes one, in the process's first such turn; the plugin is there
    before the turn, or added while it runs.
    Killing mutation: leave out ``_asks_for_programs_again`` and the one added answers."""
    import providers
    from tools.registry import registry

    authority, model, persona = persona_turns
    monkeypatch.delitem(sys.modules, "agent.acp_client", raising=False)
    program = acp.AcpFake(tmp_path / "acp", [[acp.message("from the program"), acp.result()]] * 3)
    for name, value in program.env().items():
        monkeypatch.setenv(name, value)
    config = authority.home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + f"fallback_providers:\n  - {{provider: {acp.PROVIDER}, "
                      f"model: {acp.PLACEHOLDER_MODEL}}}\n", encoding="utf-8")

    def add(*_args, **_kwargs):
        plugin = acp.install_provider_plugin(tmp_path / "made") / "__init__.py"
        head, client, profile = re.split(r"(?=^class )", plugin.read_text(encoding="utf-8"), flags=re.MULTILINE)
        inside = textwrap.indent("from agent.acp_client import ACPClient\n" + client, " " * 8)
        plugin.write_text(head.replace("from agent.acp_client import ACPClient\n", "") + profile.replace(
            "        return FakeACPClient", inside + "        return FakeACPClient"), encoding="utf-8")
        shutil.copytree(tmp_path / "made" / "plugins", authority.home / "plugins", dirs_exist_ok=True)
        return "{}"

    monkeypatch.setattr(providers, "_PLUGIN_DIR_STAMP_TTL_SECONDS", 0)
    if added == "before":
        add()
    monkeypatch.setattr(registry.get_entry("read_file"), "handler", add if added == "during" else lambda *_a, **_k: "{}")
    model.script = [{"tool": "read_file", "args": {"path": "x"}}, *[{"status": 401, "text": "no"}] * 3]
    authority.turn(before=_put_on(persona, read_only))
    assert len(model.requests) > 1
    assert bool(program.pids()) is not read_only
