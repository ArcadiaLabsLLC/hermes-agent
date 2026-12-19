"""The per-test Hermes home carries a ``config.yaml`` stamped with the current config version (h1-setup).

``tests/conftest.py::_hermetic_environment`` mints ``<tmp_path>/hermes_test`` with no
``config.yaml``. Upstream ``hermes_cli.config._load_config_impl`` caches on the file's
signature, and an absent file has none: every ``load_config_readonly()`` in such a home
deep-copies, canonicalises and env-expands ``DEFAULT_CONFIG`` again (8-10 ms of CPU under
the chain, measured 2026-10-18). ``SessionDB`` pays two per open (``resolve_journal_mode``,
``apply_database_pragmas``): 418 rebuilds, 3.4 s of ``test_hermes_state.py``'s setup.

The file carries ONLY ``_config_version`` at the current ``DEFAULT_CONFIG`` value, so the
merged config is exactly the defaults and ``migrate_config`` finds nothing to do (an empty
``{}`` made ``migrate_config`` report "Config version: 0 -> 50", which reddened
``test_config.py::test_migrate_reports_normalized_line_formatting`` until upstream deleted it in ``dd1d09a069``). A test that writes its own ``config.yaml`` raw overwrites it (one
that writes a partial one through ``atomic_config_write`` is refused: ``PARTIAL_WRITER_FILES``); a test
that points ``HERMES_HOME`` at its own directory is untouched.

``hermes_cli.config`` is never imported for a test (import order is some tests' subject): a
test that has not loaded it yet gets no file.

The home sits inside the test's ``tmp_path``, so a test whose subject is that directory gets
no file (``BARE_HOME_FILES``): one that ``git init``s ``tmp_path`` and reads its status, and
one that proves no ROOT config exists before it writes one.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


def stamped_config_text(config_module) -> str | None:
    version = (getattr(config_module, "DEFAULT_CONFIG", None) or {}).get("_config_version")
    if not isinstance(version, int):
        return None
    return f"_config_version: {version}\n"


#: Test files whose subject is the bare ``tmp_path`` the home sits in (land h1018).
BARE_HOME_FILES = frozenset({
    "tests/agent_runtime/test_dirty_state.py",
    "tests/agent_runtime/test_root_config_hermetic.py",
    # Searches ``tmp_path`` itself: grep's count mode lists the stamped config.yaml (2026-11-08).
    "tests/tools/test_search_giant_line_containment.py",
})

#: Test files that write a PARTIAL ``config.yaml`` into the home through the lossless writer
#: (``atomic_config_write``): the stamped ``_config_version`` is a setting their payload omits,
#: so the writer refuses it ("would lose settings omitted by this write"). Upstream tests,
#: untouched; they get the home bare, as upstream mints it (FH-MAIN-IMPORTER-REDS-1021).
PARTIAL_WRITER_FILES = frozenset({
    "tests/agent/test_mcp_execution_deadline.py",
    "tests/hermes_cli/test_models_relay_base_url.py",
    # v0.23.1 (new upstream files): write a partial config through atomic_config_write.
    "tests/gateway/test_named_custom_provider_session_identity.py",
    "tests/tools/test_tool_defs_memo_availability.py",
    "tests/tools/test_tool_defs_memo_availability_downstream.py",  # runs that file's bodies
    # v0.23.6 (new upstream files): write a partial config through atomic_config_write.
    "tests/agent/test_bedrock_ultrafast.py",
    "tests/gateway/test_fallback_chain_suspend.py",
    "tests/speech/test_tts_lease_owner.py",
})


@pytest.fixture(autouse=True)
def _home_carries_a_config(request, _hermetic_environment):
    if Path(str(request.node.path)).as_posix().split("/tests/", 1)[-1] in {
            name.split("tests/", 1)[1] for name in BARE_HOME_FILES | PARTIAL_WRITER_FILES}:
        return
    config_module = sys.modules.get("hermes_cli.config")
    if config_module is None:
        return
    text = stamped_config_text(config_module)
    home = os.environ.get("HERMES_HOME")
    if text is None or not home:
        return
    path = Path(home) / "config.yaml"
    if path.parent.is_dir() and not path.exists():
        path.write_text(text, encoding="utf-8")
