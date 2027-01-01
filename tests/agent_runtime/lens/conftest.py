"""Lens tests' shared fixture: the rules check before an investigate turn approves by default.

No Lens test calls a model. The exit door runs the monitor's rules check (``rules_check.py``,
RT-LENS-RULES-CHECK-BEFORE-INVESTIGATE) through the smart-approval guardian, which fails closed when
no provider answers — so every door test would read ``notified_by_rules``. The guardian's one call
(``agent_runtime.lens.guardian.guardian_verdict``, Lens's own safety-check layer) answers ``approve`` here; ``test_lens_rules_check.py``
binds its own answers over this.
"""

from __future__ import annotations

import pytest

from tests.agent_runtime.recorded_owner import recorded_owner


@pytest.fixture
def operator_turn(monkeypatch):
    """An authenticated local turn for tests that call the public tool handlers."""
    from agent_runtime import chat_turn

    monkeypatch.setattr(chat_turn, "lens_turn_scope", lambda: (None,))


class GuardianFake:
    """A guardian that answers ``answer`` (a list: one answer per call, in order) and keeps every ``(system_prompt, user_prompt)`` it was asked."""

    def __init__(self, answer: str = "approve", tokens: int | None = 212) -> None:
        self.answer = answer
        self.tokens = tokens
        self.calls: list[tuple[str, str]] = []

    def __call__(self, system_prompt: str, user_prompt: str, *, usage: dict | None = None) -> str:
        self.calls.append((system_prompt, user_prompt))
        if usage is not None:
            usage["total_tokens"] = self.tokens
        answer = self.answer.pop(0) if isinstance(self.answer, list) else self.answer  # a list: one per call
        if isinstance(answer, BaseException):
            raise answer
        return answer


@pytest.fixture(autouse=True)
def guardian(monkeypatch):
    from agent_runtime.lens import guardian as lens_guardian

    fake = GuardianFake()
    fake.real = lens_guardian.guardian_verdict  # test_lens_guardian.py calls the real layer
    monkeypatch.setattr(lens_guardian, "guardian_verdict", fake)
    return fake


@pytest.fixture(autouse=True)
def fresh_host_budget(monkeypatch):
    """The process's one host budget starts full in each test."""
    from agent_runtime.lens import host_budget

    monkeypatch.setattr(host_budget, "_shared", None)


@pytest.fixture(autouse=True)
def resolve_to(public_dns, monkeypatch):
    """Every host a Lens read names resolves public (upstream's SSRF guard asks ``url_safety._getaddrinfo``);
    ``resolve_to("10.0.0.5", ...)`` makes the next lookups answer those addresses in turn, the last one
    from then on."""
    import socket

    from utils import url_safety

    def answer(*addresses: str) -> None:
        queue = list(addresses)

        def resolve(hostname, port=None):
            address = queue.pop(0) if len(queue) > 1 else queue[0]
            family = socket.AF_INET6 if ":" in address else socket.AF_INET
            return [(family, socket.SOCK_STREAM, 6, "", (address, port or 0))]

        monkeypatch.setattr(url_safety, "_getaddrinfo", resolve)

    return answer


@pytest.fixture(autouse=True)
def _the_lens_store_waits_for_no_disk(monkeypatch):
    """Hundreds of commits in a row stood in the line of whatever else writes to this disk. The same SQL and the same
    file, without the wait: no test here is about a power cut."""
    from agent_runtime.lens import store_schema

    really = store_schema._opened

    def opened(path):
        conn = really(path)
        conn.execute("PRAGMA synchronous=OFF")
        return conn

    monkeypatch.setattr(store_schema, "_opened", opened)
