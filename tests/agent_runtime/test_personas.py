
from agent_runtime.vocabulary import AgentPersona
from agent_runtime.chat_tools import PERSONA_BLOCKED_TOOLS, validate_toolsets
from agent_runtime.chat_tools import declared_lane_toolsets, effective_toolsets


def persona(role):
    return AgentPersona(
        id=role,
        display_name=role,
        role=role,
    )


def test_role_tokens_do_not_filter_configured_toolsets():
    """There is NO role ceiling — and no per-persona list (deleted 2026-10-08).

    ``validate_toolsets`` is the normalizer this test was always really about: a
    role token does not filter the list handed to it. ``effective_toolsets``
    answers the bound profile's declaration (``declared_lane_toolsets``).
    """

    pm = persona("pm")

    assert validate_toolsets(["file", "terminal", "code_execution", "todo"]) == [
        "file", "terminal", "code_execution", "todo",
    ]
    # The profile declaration is the one list.
    assert effective_toolsets(pm) == list(declared_lane_toolsets(pm).toolsets)
    assert "harness_core" not in effective_toolsets(pm)  # expanded to members
    assert "terminal" in effective_toolsets(pm)


def test_blocked_tools_are_exposed_for_runtime_filtering():
    assert "delegate_task" in PERSONA_BLOCKED_TOOLS
    assert "memory" in PERSONA_BLOCKED_TOOLS
    assert "send_message" in PERSONA_BLOCKED_TOOLS


def test_validate_toolsets_preserves_unknown_and_deduplicates_values():
    assert validate_toolsets(["browser", "terminal", "code_execution", "made_up"]) == [
        "browser", "terminal", "code_execution", "made_up",
    ]
