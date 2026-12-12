"""The installed skills, listed with one call: a lean list and one skill's row.

Row RT-PKG-ETERNIA-LISTS-THE-INSTALLED-SKILLS-WITH-ONE-CALL (owner 2026-12-03, "All as recommended": lean
like the other list calls, detail per item, never read off the frame). Eternia's skill picker used to read
one agent's prompt context and resolve its ``available_skills_ref``; one fixture builds both that context
and the calls, so each lean row's fields and each skill's row are the values that ref resolves to.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from agent_runtime import serve_rpc
from agent_runtime.prompt_observability.installed_skills import INSTALLED_SKILL_LIST_FIELDS
from agent_runtime.serve_rpc import console_operations
from agent_runtime.serve_rpc.protocol import ERR_INVALID_PARAMS, ERR_NOT_FOUND
from agent_runtime.serve_rpc.registry import method_tier
from tests.agent_runtime.test_serve_rpc_open_chat import placed_agent, qa_persona

ROOT = Path(__file__).resolve().parents[2]
SKILLS = {"meadow-mowing": "How to mow a meadow.", "orchard-pruning": "When and where to prune.",
          "zz-river-fording": "Crossing water safely."}


def _call(method: str, params: dict | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params or {}})


def _result(method: str, params: dict | None = None) -> dict:
    reply = _call(method, params)
    assert "error" not in reply, reply
    return reply["result"]


@pytest.fixture
def installed(placed_agent):
    """Three skills in the install's own skill root, beside a placed agent."""

    from hermes_constants import get_hermes_home

    for name, description in SKILLS.items():
        folder = get_hermes_home() / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n# {name}\n")
    return placed_agent


def _agents_available_skills(instance_id: str) -> list[dict]:
    """What Eternia read before: the agent's context's ``available_skills_ref``, resolved by hash."""

    section = console_operations.prompt_observability_agent("po", {"instance_id": instance_id})["result"]
    refs = {row["available_skills_ref"] for row in section["chat_contexts"] if row.get("available_skills_ref")}
    assert len(refs) == 1, section["chat_contexts"]
    reply = console_operations.skills_catalog("catalog", {"content_hash": refs.pop()})["result"]
    assert reply["found"] is True, reply
    return reply["skills"]


def test_the_installed_list_is_the_agents_available_skills_as_lean_rows(installed):
    frame_rows = _agents_available_skills(installed["persona_instance_id"])
    assert set(SKILLS) <= {row["name"] for row in frame_rows}

    skills = _result("runtime.skills.installed.list")["skills"]

    assert skills == [{key: row.get(key) for key in INSTALLED_SKILL_LIST_FIELDS} for row in frame_rows]
    assert method_tier("runtime.skills.installed.list") == "read"


def test_an_installed_skill_row_is_lean(installed):
    skills = _result("runtime.skills.installed.list")["skills"]

    meadow = next(row for row in skills if row["name"] == "meadow-mowing")
    assert meadow == {"name": "meadow-mowing", "category": meadow["category"], "description": SKILLS["meadow-mowing"],
                      "source_kind": meadow["source_kind"], "loadable": meadow["loadable"],
                      "source": meadow["source_kind"], "pointer": None}
    assert all(set(row) == set(INSTALLED_SKILL_LIST_FIELDS) for row in skills)


def test_one_skills_detail_is_the_row_the_agents_context_carries(installed):
    frame_rows = {row["name"]: row for row in _agents_available_skills(installed["persona_instance_id"])}

    for name in SKILLS:
        skill = _result("runtime.skills.installed.get", {"skill": name})["skill"]
        # The agent's own accessible set aside (none of these is assigned to it), the row is the same.
        assert frame_rows[name]["status"] == "available"
        assert skill == frame_rows[name]
    assert method_tier("runtime.skills.installed.get") == "read"


def test_an_unknown_skill_is_not_found(installed):
    reply = _call("runtime.skills.installed.get", {"skill": "no-such-skill"})

    assert reply["error"]["code"] == ERR_NOT_FOUND
    assert reply["error"]["data"] == {"reason": "not_found", "skill": "no-such-skill"}


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("runtime.skills.installed.list", {"workspace_id": "ws"}),
        ("runtime.skills.installed.get", {}),
        ("runtime.skills.installed.get", {"skill": ""}),
        ("runtime.skills.installed.get", {"skill": 7}),
        ("runtime.skills.installed.get", {"skill": "a" * 201}),
        ("runtime.skills.installed.get", {"skill": "meadow-mowing", "name": "meadow-mowing"}),
    ],
)
def test_a_bad_param_is_invalid_params(method, params):
    reply = _call(method, params)

    assert reply["error"]["code"] == ERR_INVALID_PARAMS, reply
    assert reply["error"]["data"]["reason"] == "invalid_params"


def _imported_modules(path: Path) -> set[str]:
    found: set[str] = set()
    package = ".".join(path.relative_to(ROOT).with_suffix("").parts[:-1])
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.rsplit(".", node.level - 1)[0] if node.level > 1 else package
                found.add(f"{base}.{node.module}" if node.module else base)
            else:
                found.add(node.module or "")
    return found


@pytest.mark.parametrize(
    "relative",
    ["agent_runtime/serve_rpc/reads.py", "agent_runtime/prompt_observability/installed_skills.py",
     "agent_runtime/prompt_observability/skills_context.py"],
)
def test_the_installed_skill_reads_import_nothing_under_the_snapshot(relative):
    imported = _imported_modules(ROOT / relative)
    assert imported, relative
    assert not {name for name in imported if name == "agent_runtime.snapshot" or name.startswith("agent_runtime.snapshot.")}
