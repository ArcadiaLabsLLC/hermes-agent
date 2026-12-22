"""RT-CHAT-HEAD-CH2B-WRITERS — every per-conversation chat writer acquires the instance's head.

Plan: ``docs/agent-runtime-harness/planned/chat-head-per-profile-2026-10-26.md``
§7.2 decisions 5 and 7; test plan §7.4 (CH2B).
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
#: The process acquisition, called with no scope. Per-conversation writers pass
#: it as ``process=`` to ``persona_session_db_for``; calling it bare is the
#: pre-CH2B shape (a negative walk: over-approximation is the safe direction).
_BARE_PROCESS_ACQUIRE = re.compile(r"(?<![\w.`])_?default_persona_session_db\(\)")
#: Modules where the process acquisition is the answer by design (plan §7.2
#: decision 5's "stay PROCESS" set holds none that call it; the definition does).
_PROCESS_BY_DESIGN = {
    "agent_runtime/chats/sessions/persona_chat_durability.py",
    # The projection's PROCESS read, not a writer; the summary it feeds fans
    # out over the per_profile heads (chat_heads.per_profile_read_heads).
    "agent_runtime/snapshot/details.py",
}


def test_no_writer_calls_the_process_acquisition_bare():
    offenders = sorted(
        path.relative_to(REPO).as_posix()
        for tree in ("agent_runtime", "hermes_cli", "gateway", "tools")
        for path in (REPO / tree).rglob("*.py")
        if _BARE_PROCESS_ACQUIRE.search(path.read_text(encoding="utf-8"))
        and path.relative_to(REPO).as_posix() not in _PROCESS_BY_DESIGN
    )
    assert offenders == []
