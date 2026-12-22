"""What a chat message may do on upstream's session authority: be read, never be run, and open nothing.

Upstream runs a submitted text its parser reads as a slash command (``/yolo`` turns auto-approve on), and
``prompt.submit`` has no field that says "these are words". One seam in
``gateway/session_ingress.py::_execute_claimed`` hands each row's event here, so the text reaches the model as it was
written: a person's at Eternia's composer, a paired device's, a schedule an agent wrote. Commands keep their own calls
(``slash.exec``, ``command.dispatch``, ``config.set``).

Who started the owner does not decide it: a sender attaches to whichever owner already runs, a terminal's too. A
command stays one only for a person at upstream's own terminal or Desktop, which mark what they submit with their
``surface`` (Eternia never does), in every chat, and for an unmarked local client in a plain hermes chat. Whatever
cannot be shown to be that is words.

The same for a file mark (``@file:``, ``@folder:``, ``@diff``, ``@url:``, a ``MEDIA:`` line): the engine opens one
wherever it stands in a turn's text, so :func:`with_only_typed_marks` leaves them alone in what a person typed at this
computer and makes them words in everything else: a platform message, another agent's, a room's, a schedule's, a Work
row's, a notice that carries a tool's output. Upstream joins waiting rows into one turn, so each part is judged as the
row it came from. A paired device's own uploads stay references; its link (``gateway_gate``) checked whose they are.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

__layer__ = "lanes"
__all__ = ["take_as_words", "with_only_typed_marks"]

logger = logging.getLogger(__name__)


def take_as_words(event: Any, authority: Any, ref: Any, row: dict[str, Any]) -> None:
    """Take the gateway's command reading off ``event`` (upstream's own switch for a producer's text), unless
    ``row``, the admission it answers, is a person's own typing in hermes."""

    # MUTATION: ask only launcher_spawned and test_authority_text's senders each turn auto-approve on.
    if not _typed_in_hermes(authority, ref, row):
        event.allow_gateway_control = False


def _typed_in_hermes(authority: Any, ref: Any, row: dict[str, Any]) -> bool:
    """No signed subject sent it (a paired device, a monitor, another install; upstream makes a person's own sign-in
    the machine's owner) and no automation wrote it; and it carries a hermes client's mark, or is in a chat no agent,
    account or monitor holds, in an owner Eternia did not start (every Eternia chat is stamped before its first
    prompt; an old one carries the same keys)."""

    from gateway.session_identity import parse_authenticated_subject
    from gateway.session_ingress import row_turn_author
    from gateway.session_persistence import authority_persistence
    from gateway.session_policy import policy_for_source
    from persistence.authority.vocabulary import REPLY_SURFACES

    from agent_runtime.chats import chat_is_held
    from agent_runtime.install_roots import launcher_spawned

    try:
        policy = policy_for_source(authority.runner, authority.sessions[ref.session_id].source)
        signed = parse_authenticated_subject(row["principal_id"])
        if (signed is not None and signed[0]) or row_turn_author(policy, row) is not None:
            return False
        if (row["payload"].get("surface_v1") or {}).get("surface") in REPLY_SURFACES:
            return True
        return not launcher_spawned(os.environ) and not chat_is_held(authority_persistence(authority), ref.session_id)
    except Exception:
        logger.warning("whose message this is cannot be read; it is taken as words", exc_info=True)
        return False


async def with_only_typed_marks(authority: Any, ref: Any, row: dict[str, Any]) -> dict[str, Any]:
    """The claimed ``row`` as its turn reads it."""

    if not row.get("batch_ids"):
        return _own_marks(authority, ref, row)
    from gateway.session_authority import admission_row
    from gateway.session_persistence import authority_persistence
    from gateway.session_queue_batch import compile_claim

    # MUTATION: judge the joined row and a notice beside a person's message opens what a tool's output names.
    head = admission_row(await authority_persistence(authority).aio.admissions.get(admission_id=row["admission_id"]))
    parts = [_own_marks(authority, ref, part) for part in (head, *row["batch_rows"])]
    return {**row, "payload": compile_claim(head, parts)["payload"]}


def _own_marks(authority: Any, ref: Any, row: dict[str, Any]) -> dict[str, Any]:
    """One admission, its marks made words unless a person typed them here."""

    from agent_runtime.chat_media import remote_words

    if "text" not in (row.get("payload") or {}):
        return row  # nothing to read
    try:
        here, uploads = _marks_that_open(authority, ref, row)
    except Exception:
        logger.warning("who wrote this message cannot be read; the files it names stay closed", exc_info=True)
        here, uploads = False, {}
    # MUTATION: answer the row and test_words_open_nothing's outsiders read this computer's files.
    if here:
        return row

    def plain(text: Any) -> Any:
        if isinstance(text, list):  # an API message's parts
            return [{**part, "text": plain(part["text"])} if isinstance(part, dict) and "text" in part else part
                    for part in text]
        return remote_words(text, uploads) if isinstance(text, str) else text

    payload = {**row["payload"], "text": plain(row["payload"]["text"])}
    if "api_text" in (cli := payload.get("cli_turn_v1") or {}):
        payload["cli_turn_v1"] = {**cli, "api_text": plain(cli["api_text"])}
    return {**row, "payload": payload}


def _marks_that_open(authority: Any, ref: Any, row: dict[str, Any]) -> tuple[bool, dict[str, str]]:
    """``(a person typed it at this computer, the uploads its sender may name)``. A person's row is one a client
    submitted (never a notice, a room's, a card's, a platform's or an API's), signed by nobody but this machine and
    written by no named author."""

    from gateway.session_identity import parse_authenticated_subject
    from gateway.session_ingress import row_turn_author
    from gateway.session_operator import is_viewer_input
    from gateway.session_policy import policy_for_source

    from agent_runtime.vocabulary import DEVICE_SUBJECT_PROVIDER

    payload = row["payload"]
    policy = policy_for_source(authority.runner, authority.sessions[ref.session_id].source)
    if (not is_viewer_input(row) or "kanban_card_v1" in payload or payload.get("hermes_launched")
            or row_turn_author(policy, row) is not None):
        return False, {}
    signed = parse_authenticated_subject(row["principal_id"])
    if signed is None or not signed[0]:
        return True, {}
    device = signed[0] == DEVICE_SUBJECT_PROVIDER
    return False, _uploads(payload["text"], Path(str(authority.profile_id)), policy and policy.cwd) if device else {}


def _uploads(text: str, home: Path, cwd: str | None) -> dict[str, str]:
    """The ``@file:`` references of ``text`` to a file the owner stored for a sender (``file.attach``)."""

    from agent.context_references import parse_context_references

    workspace = Path(cwd or home)
    found = {}

    def stored(target: str) -> bool:  # in the profile, or in the workspace when ``attachments.storage`` says so
        path = (workspace / target).resolve()
        return any(path.is_relative_to((root / "attachments").resolve()) for root in (home, workspace / ".hermes"))

    for mark in parse_context_references(text, plugins=False):
        # MUTATION: keep every reference and a sender past the link's check reads any file of the workspace.
        if mark.kind == "file" and stored(mark.target):
            written = mark.raw if mark.raw[-1] in "`\"'" else f"@file:{mark.target}"
            found[written] = written
    return found
