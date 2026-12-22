"""What of a saved turn is safe to show: a plan, a patch and a provider's refusal, bounded and redacted."""

from __future__ import annotations

from agent_runtime.chat_turn.record import plan_fields as turn_plan_fields
from agent_runtime.chat_turn.engine.mission_chat_turns import records as turn_records


# ---------------------------------------------------------------------------
# T7 — todo checklist state survives the turn-store safety pass
# ---------------------------------------------------------------------------


def test_safe_todo_state_bounds_and_validates():
    long_content = "x" * (turn_plan_fields._TODO_STATE_MAX_CONTENT + 40)
    raw = [
        {"id": "1", "content": "verify lane", "status": "completed"},
        {"id": "", "content": "", "status": "weird"},
        {"id": "3", "content": long_content, "status": "in_progress"},
        "not-a-dict",
    ]
    result = turn_plan_fields.safe_todo_state(raw)
    assert result is not None
    assert [item["id"] for item in result] == ["1", "?", "3"]  # non-dict dropped, empty→"?"
    assert result[1]["content"] == "(no description)"
    assert result[1]["status"] == "pending"  # unknown status normalised
    assert len(result[2]["content"]) <= turn_plan_fields._TODO_STATE_MAX_CONTENT


def test_safe_todo_state_caps_item_count():
    raw = [{"id": str(i), "content": f"c{i}", "status": "pending"} for i in range(turn_plan_fields._TODO_STATE_MAX_ITEMS + 10)]
    result = turn_plan_fields.safe_todo_state(raw)
    assert len(result) == turn_plan_fields._TODO_STATE_MAX_ITEMS


def test_safe_todo_state_returns_none_only_when_absent_or_non_list():
    # Absence / non-list values stay None so a non-todo element never gains the
    # key. An explicit empty list is a DIFFERENT case (T9d cleared-checklist).
    assert turn_plan_fields.safe_todo_state(None) is None
    assert turn_plan_fields.safe_todo_state("nope") is None


def test_safe_todo_state_preserves_explicit_empty_for_cleared_checklist():
    # T9d: a list value — including an explicit empty one — persists as a list so
    # a reloaded turn carries the cleared-checklist signal (`[]`) exactly like the
    # live lane, instead of collapsing back to absence.
    assert turn_plan_fields.safe_todo_state([]) == []
    # A list of only-non-dict junk reduces to empty (also a cleared signal),
    # never None — the value WAS a list (present), just carried nothing valid.
    assert turn_plan_fields.safe_todo_state(["only-non-dicts"]) == []


def test_safe_elements_preserves_todo_state_only_on_todo_tools():
    todo_items = [{"id": "1", "content": "do it", "status": "in_progress"}]
    elements = turn_records._safe_elements(
        [
            {
                "kind": "tool",
                "id": "t1_tool_1",
                "turn_id": "t1",
                "seq": 1,
                "state": "settled",
                "name": "todo",
                "todo_state": todo_items,
            },
            {
                "kind": "tool",
                "id": "t1_tool_2",
                "turn_id": "t1",
                "seq": 2,
                "state": "settled",
                "name": "skill_view",
            },
        ]
    )
    assert elements[0]["todo_state"] == todo_items
    assert "todo_state" not in elements[1]  # non-todo tool gains no key


def test_safe_elements_rebounds_patch_fields_only_where_present():
    """Defence in depth over the producer cap, and absent-when-absent so a
    reloaded non-patch element cannot grow a viewer affordance."""

    elements = turn_records._safe_elements(
        [
            {
                "kind": "tool",
                "id": "t1_tool_1",
                "turn_id": "t1",
                "seq": 1,
                "state": "settled",
                "name": "patch",
                "patch_artifact": "/store/patch_diffs/" + ("d" * 900) + ".diff",
                "patch_adds": 12,
                "patch_dels": 3,
                "patch_mode": "replace",
            },
            {
                "kind": "tool",
                "id": "t1_tool_2",
                "turn_id": "t1",
                "seq": 2,
                "state": "settled",
                "name": "terminal",
            },
        ]
    )

    assert len(elements[0]["patch_artifact"]) <= 500
    assert elements[0]["patch_adds"] == 12
    assert elements[0]["patch_dels"] == 3
    assert elements[0]["patch_mode"] == "replace"
    for key in ("patch_artifact", "patch_adds", "patch_dels", "patch_mode"):
        assert key not in elements[1]


# ---------------------------------------------------------------------------
# W4 — a turn that replied with NOTHING is a fact the record can hold
# ---------------------------------------------------------------------------


def test_safe_provider_refusal_keeps_a_numeric_reset_at_bounds_text_and_drops_a_bool():
    """Positive control (layout sheet ``mission_chat_turns.md`` §2): all three
    ``reset_at`` arms in ONE fixture, so a coercion that answers ``None`` for a
    number — or admits a bool as one — cannot stay green."""

    from agent_runtime.providers import safe_provider_refusal

    as_number = safe_provider_refusal({"status_code": 429, "reset_at": 1_900_000_000.5})
    as_text = safe_provider_refusal({"status_code": 429, "reset_at": "2030-01-01T00:00:00Z" + "x" * 200})
    as_bool = safe_provider_refusal({"status_code": 429, "reset_at": True})

    assert as_number["reset_at"] == 1_900_000_000.5
    assert as_text["reset_at"].startswith("2030-01-01T00:00:00Z")
    assert len(as_text["reset_at"]) <= 80
    assert "reset_at" not in as_bool
