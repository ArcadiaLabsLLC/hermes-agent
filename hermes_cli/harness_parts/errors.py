"""The harness CLI's refusals: the error code a refusal spends, its exit code and hint, and the one error envelope.

Every harness verb that refuses goes through :func:`emit_harness_error` (a typed refusal, or a code it names)
or :func:`require_yes` (the one confirmation chokepoint for destructive verbs); both print through the one
printer (``operation_result.emit_envelope``). :func:`error_code_for_exception` reads a refusal's code from a
table (a refusal's ``reason_word``); its exit is read from its ``wire_code`` through one mapping, and :data:`ERROR_EXIT_CODES`
holds the exits of the codes a verb names without a refusal that the spelling rule does not give.
Messages are bounded and carry no absolute path (:func:`safe_error_message`).

Moved home from ``hermes_cli/harness_support.py`` (RT-PKG-EACH-HARNESS-COMMAND-ONLY-READS-ITS-WORDS-AND-CALLS-
ONE-RUNTIME-DOOR): the envelope builders are the vocabulary door's own (``list_envelope``,
``object_envelope``, ``sort_rows``), the request-JSON reader is ``request_json``, and the repo root is the one
verb's that reads it.
"""

from __future__ import annotations

import json
import re
import uuid

from agent_runtime.vocabulary import (
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
    STAGE42_SCHEMA_VERSION,
    Refusal,
    reason_code,
)
from hermes_cli.harness_parts.operation_result import emit_envelope

__layer__ = "lanes"
__all__ = [
    "ERROR_EXIT_CODES",
    "emit_harness_error",
    "error_code_for_exception",
    "exit_code_for",
    "error_envelope",
    "error_hint",
    "redact_paths",
    "require_yes",
    "safe_error_message",
]


#: A refusal's wire code to its exit family: a bad argument 2, a missing thing 3, a conflict 4, a failed handler 7.
_EXIT_BY_WIRE = {ERR_INVALID_PARAMS: 2, ERR_NOT_FOUND: 3, ERR_CONFLICT: 4, ERR_HANDLER_FAILED: 7}

#: The codes a verb names without a refusal behind them, whose exit is not the family of ``reason_code(code)``:
#: auth 5, precondition 6, confirmation 8, timeout 124, the installer's and gateway's own words, internal 1.
ERROR_EXIT_CODES = {
    "skill_slug_invalid": 2,
    "skill_installer_owned": 2,
    "local_policy": 2,
    "provider_auth_expired": 5,
    "proof_missing": 6,
    "cancel_unsupported": 6,
    "pairing_codes_pending": 6,
    "pairing_locked_out": 6,
    "removed_here": 6,
    "confirmation_required": 8,
    "runtime_unavailable": 7,
    "wrong_runtime_root": 7,
    "install_clone_failed": 7,
    "install_venv_failed": 7,
    "install_postinstall_failed": 7,
    "install_dependency_missing": 7,
    "cancel_unavailable": 7,
    "cancel_failed": 7,
    "store_corrupt": 7,
    "store_unwritable": 1,
    "internal_error": 1,
    "timeout": 124,
}


def exit_code_for(code: str) -> int:
    """The exit of a code named without a refusal: its row, else the family of its spelling."""

    return ERROR_EXIT_CODES.get(code) or _EXIT_BY_WIRE[reason_code(code)]


def emit_harness_error(exc: BaseException, *, args=None, code: str | None = None, message: str | None = None, reason: str | None = None) -> int:
    """Render one refusal. ``reason`` is the RAW word the layer below used.

    R-D6, and it exists because ``code`` is a FAMILY. Nine store refusals map
    onto ``runtime_unavailable`` and three onto ``invalid_payload``, so a caller
    that only has the code knows what to do next and cannot say what happened —
    which is exactly what S4's 12:00:40 receipt hit: the launcher wrote
    ``no_route``, hermes had said something specific, and the specific thing was
    unrecoverable from the other machine.

    Omitted rather than ``null`` when a caller passes nothing, so every envelope
    this harness has ever emitted keeps its exact byte shape (the response
    fixtures and their Launcher mirrors pin those bytes) and only the verbs that
    have a reason to give grow the key.
    """

    error_code = code or error_code_for_exception(exc)
    data = exc.wire_data() if isinstance(exc, Refusal) else {}
    safe_details = {"error_class": type(exc).__name__, **{k: v for k, v in data.items() if k not in ("reason", "retryable")}}
    envelope = error_envelope(
        error_code,
        message or safe_error_message(exc),
        # ``archive_unreadable`` / ``actors_unreadable`` are retryable for the
        # reason their exit family is 7: the file becomes readable again when an
        # AV hold releases or an operator repairs it, and the identical call then
        # succeeds. Saying ``retryable: false`` beside a 7 would have the two
        # halves of one envelope disagree about the same fault.
        retryable=getattr(exc, "retryable", False) or error_code in {"runtime_unavailable", "daemon_offline", "timeout", "archive_unreadable", "actors_unreadable", "persona_instances_unreadable"},
        safe_details=safe_details,
    )
    cleaned = str(reason or "").strip()
    if cleaned:
        envelope["error"]["reason"] = cleaned
    emit_envelope(envelope, args=args, default_output="json")
    if isinstance(exc, Refusal) and not code:
        return _EXIT_BY_WIRE.get(exc.wire_code, 1)
    return exit_code_for(error_code)


def _value_error_code(exc: BaseException) -> str:
    text = str(exc)
    return text if text in ERROR_EXIT_CODES else "invalid_request"


#: A non-refusal's type and the code it spends, first match wins. A refusal spends its ``reason_word``. A missing
#: persisted file is a lookup miss; ``JSONDecodeError`` precedes its ``ValueError`` base.
_CODE_BY_TYPE: tuple[tuple[type[BaseException], object], ...] = (
    (Refusal, lambda exc: exc.reason_word),
    (FileNotFoundError, "not_found"),
    (json.JSONDecodeError, "invalid_payload"),
    (ValueError, _value_error_code),
)


def error_code_for_exception(exc: BaseException) -> str:
    """The error code *exc* spends (:data:`_CODE_BY_TYPE`), else ``internal_error``."""

    for exc_type, code in _CODE_BY_TYPE:
        if isinstance(exc, exc_type):
            return code(exc) if callable(code) else code
    return "internal_error"


def error_envelope(code: str, message: str, *, retryable: bool = False, safe_details: dict | None = None, hint: str | None = None, correlation_id: str | None = None) -> dict:
    return {
        "schema_version": STAGE42_SCHEMA_VERSION,
        "kind": "error",
        "error": {
            "code": code,
            "message": message,
            "hint": hint or error_hint(code),
            "retryable": bool(retryable),
            "error_id": f"err_{uuid.uuid4().hex[:8]}",
            "correlation_id": correlation_id,
            "safe_details": safe_details or {},
        },
    }


def error_hint(code: str) -> str:
    return {
        "confirmation_required": "Re-run with --yes after confirming the destructive operation.",
        "not_found": "Check the id with the matching list command.",
        "workspace_not_found": "Run `hermes harness workspace list --json` and retry with a listed id.",
        "sync_conflict": "Resolve conflicts in the realm sync git repo, then retry.",
        "sync_behind": "Run `hermes harness realm sync pull <realm> --json` before publishing.",
        "sync_not_adopted": "Run `hermes harness realm sync pull <realm> --json` before publishing.",
        "sync_push_rejected": "Another member published first. Run `hermes harness realm sync pull <realm> --json`, resolve anything it holds, then publish again.",
        "sync_repo_missing": "Run `hermes harness realm sync pull <realm> --json` first — a revert reconciles against the last-pulled subtree.",
        "sync_secret_excluded": "Remove secrets/state from the realm sync allowlist source before retrying.",
        "sync_file_unreadable": "Close the program that holds the named files, or mend their permissions, then retry.",
        "sync_remote_unreachable": "Check network/git remote availability and retry.",
        "sync_auth_failed": "Provide a fresh launcher-brokered credential via --credential-file or HERMES_REALM_SYNC_CREDENTIAL.",
        # The default hint says "retry after correcting the request", which is
        # the one thing that cannot help here: nothing about the request is
        # wrong. These two name the FILE instead — and they are two hints for the
        # same reason they are two codes (errors.py: the operator's cure must not
        # be mislabelled), because repairing the archive copy does nothing for an
        # undecodable live actor file and vice versa.
        #
        # CORRECTED 2026-08-19 (MCF-47(iii)). This said ``store/office_archive/``
        # and sent the operator to the WRONG TREE. ``store_root()/office_archive``
        # is the archived office SURFACE graveyard written by ``harness office
        # archive-surface``; the error is raised from reads of
        # ``office.office_archived_actor_path`` — ``office/<ws>/archive/<actor>.json``
        # — which is a different directory reached by a near-identical name. An
        # operator following the old hint would have repaired nothing and found
        # nothing, on the one taxonomy row whose whole purpose is to name the file.
        # ``core_cache.py``'s exclusion note already spells out that these two
        # trees are distinct; this hint is where that distinction was lost.
        "archive_unreadable": "Repair or remove the undecodable archived actor copy under office/<workspace-id>/archive/ in the runtime store, then retry the same command.",
        "actors_unreadable": "Repair or remove the undecodable actor file named in the message, or pass --persona-instance-id to place the instance, then retry.",
        # Its own hint for the reason the default is wrong here: "retry after
        # correcting the request" invites exactly the re-add this refusal
        # exists to stop. The cure is a NEW create, and the same wording is on
        # the RPC arm's message so an operator meeting it on either lane reads
        # one instruction.
        "actor_archived": "This actor key was deleted on this server. Drop the local row; re-placing the agent is a new create with a new id, never a re-add of this key. `harness office actor-restore` (or --resurrect) is the deliberate exception.",
        # Names the promotion, because the default's "correct the request" is
        # unreachable advice: the id the operator typed is the right one.
        "realm_default_workspace": "This workspace is the realm's default. Promote another workspace as the realm default first, then re-run the same delete.",
        # Both name the operator's actual next move rather than the default's
        # "inspect safe_details": the details carry only the slug, which is the
        # one thing the operator already typed.
        "skill_slug_invalid": "Use a bare slug or <category>/<name>; see `hermes harness skills inventory --json` for the catalog spelling.",
        "skill_installer_owned": "This id is reinstalled from repo source on every pull. Remove it from agent_runtime.install_roots.profile_home.CANONICAL_SHARED_SKILL_IDS and docs/agent-runtime-harness/harness-skills/ instead.",
    }.get(code, "Inspect safe_details and retry after correcting the request.")


_ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:[\\/]|[\\/])[^\s\"']*[\\/][^\s\"']*")


def redact_paths(text: str) -> str:
    """Replace absolute filesystem paths with their basename.

    The error contract forbids absolute paths in messages (they leak the
    runtime root). A bare `realm_nope.json` is enough for the operator.
    """

    def _basename(match: re.Match[str]) -> str:
        token = match.group(0)
        return re.split(r"[\\/]", token)[-1] or token

    return _ABS_PATH_RE.sub(_basename, text)


def safe_error_message(exc: BaseException) -> str:
    text = " ".join(str(exc or type(exc).__name__).split())
    text = redact_paths(text)
    return text[:300] or type(exc).__name__


def require_yes(
    args,
    code: str = "confirmation_required",
    *,
    message: str | None = None,
    safe_details: dict | None = None,
) -> bool:
    """The ONE confirmation chokepoint for destructive harness verbs.

    ``message`` / ``safe_details`` exist so a verb can name WHAT it is about to
    destroy. A caller told to re-run with ``--yes`` against a bare "this
    destructive operation" string is confirming a SENTENCE, not a target — and
    on a lane where ids are opaque (``terminal:sess-8f2c``) that is precisely
    how the wrong thing gets killed. Both are optional and default to the
    historical text, so every existing caller stays byte-identical; a verb that
    CAN identify its target passes it here rather than printing a competing
    confirmation envelope of its own.
    """

    if getattr(args, "yes", False) or getattr(args, "dry_run", False):
        return True
    emit_envelope(
        error_envelope(
            code,
            message or "This destructive operation requires --yes.",
            retryable=False,
            safe_details=safe_details,
        ),
        args=args,
        default_output="json",
    )
    return False
