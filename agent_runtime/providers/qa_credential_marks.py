"""QA equipment: a QA copy marks its own provider credential spent or refused, and clears the mark.

Row RT-FU-A-QA-COPY-CAN-MARK-ITS-OWN-PROVIDER-CREDENTIAL-SPENT-OR-REFUSED. A provider's ``readiness``
(``visibility.provider_readiness``) is read from the health of the credential turns spend; without this,
``quota_exhausted`` and ``auth_failed`` are reached only by a real 429 or 401, which a QA fixture key never
draws. ``hermes harness auth mark <provider> spent|refused|clear`` writes that health through the pool's
own marking (``CredentialPool.mark_exhausted_and_rotate`` with a 429 or a 401; ``reset_status`` to clear),
so the fact stays the pool's and nothing new is stored.

* Only in a Launcher QA namespace (``install_roots.qa_namespace``): anywhere else it refuses
  (``qa_namespace_required``) before reading a pool, so it never ships as a user lever.
* It marks every credential of the provider readiness can read, for a day, under the reason
  :data:`QA_MARK_REASON`: marking only the one in use let the pool rotate to a healthy sibling (two keys
  seeded from the environment, ``ANTHROPIC_TOKEN`` and ``ANTHROPIC_API_KEY``), so the mark answered ok while
  readiness stayed ``signed_in_unverified`` (RT-FU-A-QA-MARK-MOVES-AN-ENV-SEEDED-KEYS-READINESS). ``clear``
  lifts only credentials carrying that reason, never a real cooldown.
* It prints the provider, the mark and the readiness ``build_provider_visibility`` now answers; never a
  key, a label or a token preview. A mark whose readiness did not move refuses (``mark_did_not_take``)
  and names the readiness it read.
"""

from __future__ import annotations

import json
import time
from enum import StrEnum
from typing import Any

__layer__ = "stores"

__all__ = ["QA_MARK_REASON", "QaMark", "QaMarkNotTaken", "QaMarkRefused", "auth_mark_command", "mark_qa_credential"]

#: The reason a QA mark carries on the pooled credential: ``clear`` lifts only what bears it.
QA_MARK_REASON = "qa_marked"

#: How long a mark holds: past a QA run, so the pool's own cooldown lift never ends it mid-check.
_MARK_SECONDS = 24 * 3600


class QaMark(StrEnum):
    SPENT = "spent"
    REFUSED = "refused"
    CLEAR = "clear"


#: The status a mark writes: 429 reads ``rate_limited`` (readiness ``quota_exhausted``), 401 ``auth_failed``.
# MUTATION: 429 for both and test_a_qa_copy_marks_its_credential_spent_then_refused_then_clears_it reddens.
_STATUS = {QaMark.SPENT: 429, QaMark.REFUSED: 401}


#: The readiness each mark must reach; a clear must leave both.
_REACHED = {QaMark.SPENT: "quota_exhausted", QaMark.REFUSED: "auth_failed"}


class QaMarkRefused(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class QaMarkNotTaken(QaMarkRefused):
    """The mark was written and readiness did not move: ``readiness`` is what it read."""

    def __init__(self, readiness: str) -> None:
        super().__init__("mark_did_not_take")
        self.readiness = readiness


def mark_qa_credential(provider: str, mark: QaMark) -> str:
    """Mark (or clear) ``provider``'s credential in a QA namespace; the provider's readiness after it."""

    from agent.credential_pool import load_pool

    from agent_runtime.install_roots import qa_namespace

    # MUTATION: drop this check and test_outside_a_qa_namespace_the_mark_is_refused reddens.
    if not qa_namespace():
        raise QaMarkRefused("qa_namespace_required")
    from .credential_source import visible_entries

    pool = load_pool(provider)
    entries = visible_entries(provider, pool.entries())
    if not entries:
        raise QaMarkRefused("no_credential")
    if mark is QaMark.CLEAR:
        for entry in entries:
            if entry.last_error_reason == QA_MARK_REASON:
                pool.reset_status(entry.id)
    else:
        # MUTATION: mark only entries[0] and test_a_mark_moves_a_provider_with_two_env_seeded_keys reddens.
        for entry in entries:
            pool.mark_exhausted_and_rotate(
                status_code=_STATUS[mark], credential_id=entry.id,
                error_context={"reason": QA_MARK_REASON, "reset_at": time.time() + _MARK_SECONDS})
    readiness = _readiness(provider)
    # MUTATION: drop this check and test_a_mark_that_does_not_move_readiness_refuses reddens.
    if readiness != _REACHED.get(mark, readiness) or (mark is QaMark.CLEAR and readiness in _REACHED.values()):
        raise QaMarkNotTaken(readiness)
    return readiness


def _readiness(provider: str) -> str:
    from .visibility import build_provider_visibility

    row = next((p for p in build_provider_visibility()["providers"] if p["id"] == provider), None)
    return "not_connected" if row is None else row["readiness"]


def auth_mark_command(args: Any) -> int:
    """``hermes harness auth mark <provider> spent|refused|clear``: one JSON line, never a credential."""

    provider, mark = str(getattr(args, "provider", "") or ""), QaMark(args.mark)
    try:
        readiness = mark_qa_credential(provider, mark)
    except QaMarkNotTaken as not_taken:
        print(json.dumps({"ok": False, "code": not_taken.code, "provider": provider, "mark": mark.value,
                          "readiness": not_taken.readiness}))
        return 1
    except QaMarkRefused as refused:
        print(json.dumps({"ok": False, "code": refused.code}))
        return 1
    except Exception as exc:  # health: allow BLE001 -- the class name only: a pool error may hold a token
        print(json.dumps({"ok": False, "code": "internal_error", "error": type(exc).__name__}))
        return 1
    print(json.dumps({"ok": True, "provider": provider, "mark": mark.value, "readiness": readiness}))
    return 0
