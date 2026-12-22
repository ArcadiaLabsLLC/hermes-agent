"""Resolved client changes invalidate reuse, without exposing their secrets."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agent_runtime.chats import (
    PersonaChatRuntimeRegistry,
)
from agent_runtime.chat_turn import OperatorTurn, operator_turn_actor
from agent_runtime.chat_turn import AgentRunRequest


def _execution(registry, runtime, factory):
    request = AgentRunRequest(
        profile=None,
        root_chat_session_id="root",
        session_id="tip",
        persona_chat_runtime_registry=registry,
        persona_chat_runtime_signature="context",
        persona_chat_native_revision="revision",
    )
    execution = OperatorTurn(None, None, request)
    execution.runtime = deepcopy(runtime)
    # The actor build is the leaf (``open_session``: a gateway session around the constructed agent).
    execution.open_session = factory
    operator_turn_actor.acquire_session(execution)
    return execution


@pytest.mark.parametrize(
    "field, changed",
    [
        ("base_url", "https://other.invalid/v1"),
        ("api_key", "new-secret"),
        ("api_mode", "responses"),
        ("model", "other-model"),
        ("provider", "other-provider"),
    ],
)
def test_resolved_client_change_rebuilds_and_reports_names_only(field, changed, caplog):
    runtime = dict(
        provider="custom",
        model="model",
        api_mode="chat_completions",
        base_url="https://first.invalid/v1",
        api_key="old-secret",
    )
    factory = Mock(side_effect=lambda: SimpleNamespace(close=Mock()))
    registry = PersonaChatRuntimeRegistry()
    first = _execution(registry, runtime, factory)
    with caplog.at_level("INFO"):
        second = _execution(registry, {**runtime, field: changed}, factory)
    assert second.agent is not first.agent
    first.agent.close.assert_called_once_with()
    assert second.timing["resident_actor_reused"] == 0
    assert second.timing["resident_rebuild_component_resolved_runtime"] == 1
    assert "old-secret" not in caplog.text and "new-secret" not in caplog.text
    assert "first.invalid" not in caplog.text and "other.invalid" not in caplog.text


def test_unchanged_client_reuses_but_clears_turn_state_and_keeps_usage_anchor():
    anchor = {"prompt_tokens": 12}
    agent = SimpleNamespace(
        close=Mock(),
        _usage_anchor=anchor,
        session_prompt_tokens=12,
        _interrupt_requested=True,
    )
    factory = Mock(return_value=agent)
    registry = PersonaChatRuntimeRegistry()
    _execution(registry, {"provider": "custom"}, factory)
    second = _execution(
        registry, {"provider": "custom", "diagnostic_count": 2}, factory
    )
    assert second.agent is agent and factory.call_count == 1
    assert second.timing["resident_actor_reused"] == 1
    # The engine's turn adopts the reused actor (``operator_turn_actor.adopt_actor``, in the door): that is
    # where the last turn's counters and stop are cleared and the usage anchor kept. Its ids went as it ended
    # (``_finish_resident_persona_chat_agent``; a turn that raised evicts its actor), and upstream binds the next ones.
    operator_turn_actor.adopt_actor(second, second.agent)
    assert agent._usage_anchor is anchor
    assert agent.session_prompt_tokens == 0
    assert not agent._interrupt_requested
