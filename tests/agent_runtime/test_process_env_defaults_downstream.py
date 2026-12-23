"""Process-env defaults are applied by process composers, never by plugin code (v0216 plan §2).

Gate for the class "a process default written at plugin-load time": the third instance was
upstream's ``profiles.describe`` red at v0.21.6 (its lazy discovery ran the harness plugin's
``register()``, which wrote ``HERMES_KANBAN_CLAIM_TTL_SECONDS``).
"""

from __future__ import annotations

import os


from hermes_cli.harness_parts.process_env_defaults import HARNESS_PROCESS_ENV_DEFAULTS

def test_the_serve_composer_carries_the_defaults_its_conversation_engine_reads(monkeypatch):
    """Conversations run in the serve's own process now (the worker process is retired),
    so the serve's composer is the one that must write the defaults."""
    import types

    from hermes_cli.harness_parts import serve_commands as commands

    for key in HARNESS_PROCESS_ENV_DEFAULTS:
        monkeypatch.delenv(key, raising=False)
    # A non-ndjson transport is refused right after the composer step, before any boot.
    assert commands._cmd_serve(types.SimpleNamespace(ndjson=False)) != 0
    for key, value in HARNESS_PROCESS_ENV_DEFAULTS.items():
        assert os.environ.get(key) == value, key
