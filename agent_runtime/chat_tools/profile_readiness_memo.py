"""A persona's profile readiness, computed once per 15 s and shared by every reader of one build.

Readiness is assembled from on-disk profile, skill and config state and is read BOTH by the tool-visibility
resolve and by the agents-drawer summary (``snapshot``, ``persona_templates.rows``): computing it twice per agent
per build was pure waste. :class:`ProfileReadinessMemo` keeps one short-TTL answer per readiness input set. It is
NOT a process-lifetime cache: the leaf reads under ``profile_readiness_for_persona`` are mtime-invalidated
themselves and an entry lapses after its TTL, so a genuine on-disk change surfaces on the first build after it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from agent_runtime.vocabulary import AgentPersona
from agent_runtime.vocabulary import register_process_state
from agent_runtime.profile_readiness import profile_readiness_for_persona

__layer__ = "stores"


@dataclass(frozen=True, slots=True)
class _Entry:
    at: float
    resolver: Callable[[AgentPersona], dict[str, Any]]
    value: tuple[tuple[str, Any], ...]


def _readiness_key(persona: AgentPersona) -> tuple[Any, ...]:
    def text(field: str) -> str:
        return str(getattr(persona, field, "") or "")

    def names(field: str) -> tuple[str, ...]:
        return tuple(getattr(persona, field, []) or [])

    return (
        text("id"),
        text("hermes_profile"),
        names("skills"),
        names("required_mcp_servers"),
        text("provider"),
        text("model"),
        text("api_mode"),
    )


def _readiness_persona(key: tuple[Any, ...]) -> AgentPersona:
    """The persona the resolver reads: only the readiness inputs, so two personas with one key share an answer."""

    persona_id, hermes_profile, skills, required_mcp_servers, provider, model, api_mode = key
    return AgentPersona(
        id=persona_id,
        display_name=persona_id,
        role=persona_id,
        provider=provider or None,
        model=model or None,
        api_mode=api_mode,
        system_prompt_path="",
        hermes_profile=hermes_profile or None,
        skills=list(skills),
        required_mcp_servers=list(required_mcp_servers),
    )


class ProfileReadinessMemo:
    """One readiness answer per input set, for ``ttl_seconds``; cleared whole past ``max_entries``.

    An entry is also keyed on the resolver's identity, so a replaced ``profile_readiness_for_persona`` (a test's
    monkeypatch) misses at once instead of serving the old resolver's answer.
    """

    def __init__(self, *, ttl_seconds: float = 15.0, max_entries: int = 512) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._entries: dict[tuple[Any, ...], _Entry] = {}

    def readiness(self, persona: AgentPersona) -> dict[str, Any]:
        """``profile_readiness_for_persona(persona)``, from this memo while the entry is fresh."""

        key = _readiness_key(persona)
        resolver = profile_readiness_for_persona
        now = time.monotonic()
        entry = self._entries.get(key)
        if entry is not None and entry.resolver is resolver and now - entry.at < self._ttl_seconds:
            return dict(entry.value)
        value = tuple(resolver(_readiness_persona(key)).items())
        if len(self._entries) >= self._max_entries:
            self._entries.clear()
        self._entries[key] = _Entry(at=now, resolver=resolver, value=value)
        return dict(value)

    def stamps(self) -> dict[tuple[Any, ...], float]:
        """Each held key and when its answer was computed (``time.monotonic``)."""

        return {key: entry.at for key, entry in self._entries.items()}

    def clear(self) -> None:
        self._entries.clear()


PROFILE_READINESS = ProfileReadinessMemo()

register_process_state(__name__, PROFILE_READINESS.clear, holds=("PROFILE_READINESS",))


def profile_readiness_for_visibility(persona: AgentPersona) -> dict[str, Any]:
    """The persona's profile readiness through the shared memo."""

    return PROFILE_READINESS.readiness(persona)
