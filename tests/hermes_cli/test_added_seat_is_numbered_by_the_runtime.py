"""A second seat of an agent wears ``Name · 2`` whichever door placed it.

Row Eternia ``MC-OLD-PLACEMENT-PATH-NAMES-A-SECOND-SEAT-WITH-PARENTHESES`` (owner
2026-11-19: numbered per agent across every workspace; the runtime owns instance names):
the argv ``--add-instance`` doors stored the caller's name verbatim, so Eternia counted
``QA Agent (2)`` itself on that lane. ``AgentPlace.new_instance`` — the one placing
sequence every door runs — numbers the name with ``placed_seat_display_name`` before the seat
store writes it, so the caller sends the agent's plain name and reads back the seat's. Driven
through the real argparse tree, the door Eternia's argv lane uses.

MUTATION: pass ``request.display_name`` unnumbered in ``AgentPlace.new_instance`` and
``test_a_second_seat_of_an_agent_wears_the_next_number`` reds (seen 2026-12-20).

Since RT-THE-OLD-CREATE-NO-LONGER-PLACES-OR-COPIES-AN-AGENT the argv ``--add-instance`` places
through ``runtime.agent.place``'s sequence, which seats in a workspace that exists; the open-chat
door no longer places.
"""

from __future__ import annotations

import json

import pytest

from tests.agent_runtime.office_seed import seed_workspace_record
from tests.hermes_cli.test_placement_id_discriminability import (  # the module's fixtures
    _dispatch,
    hermetic_runtime_root,
    qa_persona,
)


@pytest.fixture(autouse=True)
def workspaces(hermetic_runtime_root):
    from agent_runtime.office import OfficeStore

    for workspace in ("ws_a", "ws_b", "ws_c"):
        seed_workspace_record(workspace)
        OfficeStore().ensure_surface(workspace, created_by="seed")


def _add(capsys, name: str | None, workspace: str, *extra: str) -> dict:
    code = _dispatch([
        "harness", "persona", "instance", "create",
        "--persona", "qa",
        "--title", "New operator chat",
        *(["--display-name", name] if name else []),
        "--add-instance",
        "--workspace-id", workspace,
        "--json",
        *extra,
    ])
    data = json.loads(capsys.readouterr().out)
    assert code == 0, data
    return data


def test_a_second_seat_of_an_agent_wears_the_next_number(qa_persona, capsys):
    first = _add(capsys, "QA Agent", "ws_a")
    second = _add(capsys, "QA Agent", "ws_b", "--client-message-id", "cmid-seat-1")
    again = _add(capsys, "QA Agent", "ws_b", "--client-message-id", "cmid-seat-1")
    assert first["display_name"] == "QA Agent"
    assert second["display_name"] == "QA Agent · 2"
    assert again["persona_instance_id"] == second["persona_instance_id"]
    assert again["display_name"] == "QA Agent · 2"


def test_a_name_no_other_seat_wears_is_kept_as_sent(qa_persona, capsys):
    _add(capsys, "QA Agent", "ws_a")
    assert _add(capsys, "Night shift", "ws_a")["display_name"] == "Night shift"


def test_a_third_seat_takes_the_next_number(qa_persona, capsys):
    _add(capsys, "QA Agent", "ws_a")
    _add(capsys, "QA Agent", "ws_b")
    assert _add(capsys, "QA Agent", "ws_c")["display_name"] == "QA Agent · 3"


def test_the_place_numbers_a_seat_it_names_itself_and_says_so(qa_persona, capsys):
    _add(capsys, "QA Agent", "ws_a")
    assert _add(capsys, None, "ws_b")["display_name"] == "QA Agent · 2"
