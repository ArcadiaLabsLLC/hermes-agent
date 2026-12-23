"""The installed skills, listed with one call: a lean list and one skill's row.

Row RT-PKG-ETERNIA-LISTS-THE-INSTALLED-SKILLS-WITH-ONE-CALL (owner 2026-12-03, "All as recommended": lean
like the other list calls, detail per item, never read off the frame). Eternia's skill picker used to read
one agent's prompt context and resolve its ``available_skills_ref``; one fixture builds both that context
and the calls, so each lean row's fields and each skill's row are the values that ref resolves to.
"""

from __future__ import annotations


import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.prompt_observability.installed_skills import INSTALLED_SKILL_LIST_FIELDS
from agent_runtime.rpc_methods import console_operations
from agent_runtime.serve_methods import ERR_INVALID_PARAMS, ERR_NOT_FOUND
from agent_runtime.serve_methods import method_tier
from agent_runtime.vocabulary import LOCAL_CONSOLE
from agent_runtime.prompt_observability import skills_resolver
from tests.agent_runtime.placed_agent import placed_agent, qa_persona  # noqa: F401  (fixtures)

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
    """What Eternia read before: the agent's context's ``available_skills_ref``, resolved by hash.

    Read as this computer's console: a call naming no caller is no reader at all (493ec2dc5f)."""

    console = serve_rpc.RpcContext(caller=LOCAL_CONSOLE)
    section = console_operations.prompt_observability_agent("po", {"instance_id": instance_id}, console)["result"]
    refs = {row["available_skills_ref"] for row in section["chat_contexts"] if row.get("available_skills_ref")}
    assert len(refs) == 1, section["chat_contexts"]
    reply = console_operations.skills_catalog("catalog", {"content_hash": refs.pop()}, console)["result"]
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
                      "source": meadow["source_kind"], "pointer": None, "duplicates": []}
    assert all(set(row) == set(INSTALLED_SKILL_LIST_FIELDS) for row in skills)


def test_a_categorized_skill_goes_by_the_name_a_turn_loads_and_a_double_says_so(placed_agent):
    from agent_runtime.install_roots import get_shared_skills_dir
    from agent_runtime.skills import build_shared_catalog, resolve_skill_pointer, skill_pointers

    def lists():
        """The app's list and this computer's own, by name."""
        rows = [row for row in _result("runtime.skills.installed.list")["skills"] if row["name"] in ("tides", "winds")]
        return rows, [row for row in build_shared_catalog()[2] if row["slug"] in ("tides", "winds")]

    def loads(name):
        return resolve_skill_pointer(skill_pointers([f"local/{name}"])[0]).candidate

    folder = get_shared_skills_dir()
    for place in ("sea/tides", "sea/winds"):
        (folder / place).mkdir(parents=True)
        (folder / place / "SKILL.md").write_text(f"---\nname: {place[4:]}\ndescription: Reads.\n---\n", encoding="utf-8")
    (tides, winds), own = lists()
    assert (tides["name"], tides["category"], tides["pointer"], tides["loadable"]) == ("tides", "sea", "local/tides", True)
    assert [(row["slug"], row["category"], row["loads"]) for row in own] == [("tides", "sea", True), ("winds", "sea", True)]
    assert loads("tides").skill_dir == folder / "sea/tides"

    (folder / "tides").mkdir()
    (folder / "tides/SKILL.md").write_text("---\nname: tides\ndescription: Another.\n---\n", encoding="utf-8")
    skills_resolver._skill_catalog_memo.update(rows=None, at=0.0)
    (tides, winds), own = lists()
    places = ["shared skills/sea/tides", "shared skills/tides"]
    # MUTATION: take the catalog's name whole and the app lists "tides" and "sea_tides", and neither says why.
    assert (sorted(tides["duplicates"]), tides["loadable"], tides["pointer"]) == (places, False, None)
    assert all(place in tides["description"] for place in places)
    assert (sorted(own[0]["duplicates"]), own[0]["loads"], loads("tides")) == (places, False, None)
    assert winds["duplicates"] == [] == own[1]["duplicates"] and winds["loadable"]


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


