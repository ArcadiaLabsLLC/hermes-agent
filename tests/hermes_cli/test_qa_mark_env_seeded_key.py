"""RT-FU-A-QA-MARK-MOVES-AN-ENV-SEEDED-KEYS-READINESS: a QA mark moves the provider's readiness when its keys
came from the environment, and says so when it did not.

Seen live: ``hermes harness auth mark anthropic spent`` answered ok while readiness stayed
``signed_in_unverified``. Reproduced (one process and across fresh processes, root and profile homes): a
single env-seeded key holds the mark; with two env-seeded keys (``ANTHROPIC_TOKEN`` and
``ANTHROPIC_API_KEY``) the mark spent the one in use, the pool rotated to the healthy sibling, and readiness
read that one. The mark now writes every credential readiness can read, and refuses
(``mark_did_not_take``, with the readiness it read) when readiness did not move. Driven through the CLI
door, readiness read through ``build_provider_visibility``.
"""

from __future__ import annotations

import pytest

from tests.hermes_cli.test_harness_auth_commands import _run

_KEYS = {"ANTHROPIC_API_KEY": "sk-ant-api03-synthetic-fixture-key-000000000000",
         "ANTHROPIC_TOKEN": "sk-ant-api03-synthetic-fixture-key-111111111111"}


def _readiness() -> str:
    from agent_runtime.providers import build_provider_visibility

    return next(p for p in build_provider_visibility()["providers"] if p["id"] == "anthropic")["readiness"]


@pytest.fixture
def qa_copy(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_NAMESPACE", "stagec-marks")
    return monkeypatch


@pytest.mark.parametrize("env_vars", [("ANTHROPIC_API_KEY",), ("ANTHROPIC_API_KEY", "ANTHROPIC_TOKEN")])
def test_a_mark_moves_a_provider_with_two_env_seeded_keys(qa_copy, capsys, env_vars):
    """Killing mutation (seen red): mark only ``entries[0]`` -> the two-key case reads signed_in_unverified."""
    for var in env_vars:
        qa_copy.setenv(var, _KEYS[var])
    before = _readiness()

    seen = [_run(capsys, "mark", "anthropic", mark) for mark in ("spent", "refused", "clear")]

    assert before == "signed_in_unverified"
    assert [(code, answer["readiness"]) for code, answer, _ in seen] == [
        (0, "quota_exhausted"), (0, "auth_failed"), (0, before)]
    assert _readiness() == before
    assert not any(key in printed for _, _, printed in seen for key in _KEYS.values())


def test_a_mark_that_does_not_move_readiness_refuses(qa_copy, capsys, monkeypatch):
    """Killing mutation (seen red): drop the reached-readiness check -> the mark answers ok."""
    from agent.credential_pool import CredentialPool

    qa_copy.setenv("ANTHROPIC_API_KEY", _KEYS["ANTHROPIC_API_KEY"])
    monkeypatch.setattr(CredentialPool, "mark_exhausted_and_rotate", lambda self, **kwargs: None)

    code, answer, printed = _run(capsys, "mark", "anthropic", "spent")

    assert (code, answer) == (1, {"ok": False, "code": "mark_did_not_take", "provider": "anthropic",
                                  "mark": "spent", "readiness": "signed_in_unverified"})
    assert _KEYS["ANTHROPIC_API_KEY"] not in printed
