from __future__ import annotations

import types

import pytest

from agent_runtime.providers.runtime_environment import missing_runtime_packages_for, runtime_environment_status

from agent_runtime.vocabulary import AgentPersona, AgentRun
from types import SimpleNamespace

Task = SimpleNamespace
from agent_runtime.agents import GPTPersonaRuntime
from agent_runtime.vocabulary import ModelChoice
from agent_runtime.providers.health import provider_health_for_models
from hermes_cli.harness_parts.status.read import build_status
from agent_runtime.vocabulary import RunState
from hermes_time import now


def _choice() -> ModelChoice:
    return ModelChoice(provider="openai-codex", model="gpt-5.5", api_mode="codex_responses")


def test_provider_health_reports_runtime_profile_and_interpreter(isolate_agent_runtime_root):
    health = provider_health_for_models([_choice()])

    assert "interpreter" in health
    assert health["runtime_root"] == str(isolate_agent_runtime_root)
    assert health["hermes_profile"]
    assert "openai" in health["required_packages"]
    assert "issues" in health


def test_status_includes_provider_runtime_health(isolate_agent_runtime_root):
    status = build_status()

    assert "runtime_health" in status
    assert "interpreter" in status["runtime_health"]
    assert status["runtime_health"]["runtime_root"] == str(isolate_agent_runtime_root)
