"""``hermes harness auth set-key|login|mark``: read the words, call the providers door, print one JSON line each.

The credential write (``set_key``), the browser sign-in (``sign_in``) and the QA mark (``mark_qa_credential``)
are the providers feature's. The verbs here read the secret off stdin (never argv, never echoed: the first line,
so a caller that keeps the pipe open does not block on EOF; a trailing ``\\r`` dropped), print the answer and
pick the exit code. An unexpected failure prints its class name only: a credential was in scope.
"""

from __future__ import annotations

import json
import sys

__layer__ = "lanes"
__all__ = ["_cmd_auth_login", "_cmd_auth_mark", "_cmd_auth_set_key"]


def _print(row: dict) -> None:
    print(json.dumps(row), flush=True)


def _read_secret_from_stdin() -> str | None:
    line = sys.stdin.readline()
    return line.rstrip("\n").rstrip("\r").strip() if line else None


def _cmd_auth_set_key(args) -> int:
    """``set-key <provider> --stdin [--label L] [--profile P]``: the only way in is stdin, so the verb never
    blocks a GUI on a prompt."""
    from agent_runtime.providers import NonInteractiveAuthError, set_key

    if not getattr(args, "stdin", False):
        _print({"ok": False, "error": "set-key reads the secret from stdin; pass --stdin.", "code": "stdin_required"})
        return 2
    secret = None
    try:
        secret = _read_secret_from_stdin()
        if secret is None:
            raise NonInteractiveAuthError("No secret on stdin. Write the value followed by a newline.",
                                          code="empty_stdin")
        ack = set_key(str(getattr(args, "provider", "") or ""), secret, label=getattr(args, "label", None),
                      profile=getattr(args, "profile", None))
    except NonInteractiveAuthError as exc:
        _print({"ok": False, "error": exc.reason, "code": exc.code})
        return 1
    except Exception as exc:  # health: allow BLE001 -- class name only: a credential value was in scope
        _print({"ok": False, "error": f"set-key failed ({type(exc).__name__})", "code": "internal_error"})
        return 1
    finally:
        secret = None  # hygiene: drop the reference promptly
    _print(ack)
    return 0


def _cmd_auth_login(args) -> int:
    """``login <provider> --json [--flow F] [--profile P]``: the sign-in's events as NDJSON."""
    from agent_runtime.providers import sign_in

    return sign_in(str(getattr(args, "provider", "") or ""), emit=_print, profile=getattr(args, "profile", None),
                   flow=getattr(args, "flow", None))


def _cmd_auth_mark(args) -> int:
    """``mark <provider> spent|refused|clear`` (QA namespaces only): the provider, mark and readiness now."""
    from agent_runtime.providers import QaMark, QaMarkNotTaken, QaMarkRefused, mark_qa_credential

    provider, mark = str(getattr(args, "provider", "") or ""), QaMark(args.mark)
    try:
        readiness = mark_qa_credential(provider, mark)
    except QaMarkNotTaken as not_taken:
        _print({"ok": False, "code": not_taken.code, "provider": provider, "mark": mark.value,
                "readiness": not_taken.readiness})
        return 1
    except QaMarkRefused as refused:
        _print({"ok": False, "code": refused.code})
        return 1
    except Exception as exc:  # health: allow BLE001 -- the class name only: a pool error may hold a token
        _print({"ok": False, "code": "internal_error", "error": type(exc).__name__})
        return 1
    _print({"ok": True, "provider": provider, "mark": mark.value, "readiness": readiness})
    return 0
