"""Credential health and refusal: one pooled credential's typed health, its preview, and the tokens any profile refused."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Optional

from agent_runtime.upstream_doors import classify_exhausted_status, exhausted_until, format_exhausted_status

__layer__ = "stores"
__all__ = [
    "_credential_health",
    "credential_token_preview",
    "folded_health",
    "namespace_auth_stores",
    "refused_tokens",
    "token_digest",
]


def _credential_health(entry) -> dict:
    """Typed health for one pooled credential, derived from the SAME upstream
    classification the human `hermes auth list` uses — reused, never
    re-implemented, so there is exactly one authority on what "401 vs 429 vs
    dead" means. A healthy credential carries no annotation; an exhausted one
    is split into auth_failed / rate_limited / exhausted with the retry window;
    a dead credential (which the human list renders with NO marker — a latent
    "looks healthy" bug) is surfaced explicitly.
    """
    from agent.credential_pool import STATUS_DEAD, STATUS_EXHAUSTED

    last_status = getattr(entry, "last_status", None)
    if last_status not in {STATUS_EXHAUSTED, STATUS_DEAD}:
        return {"state": "healthy"}

    message = format_exhausted_status(entry).strip()
    if last_status == STATUS_DEAD:
        return {
            "state": "dead",
            "code": getattr(entry, "last_error_code", None),
            "reason": getattr(entry, "last_error_reason", None),
            "retry_at": None,
            "message": message or "credential dead (re-auth required)",
        }

    label, retryable = classify_exhausted_status(entry)
    # A provider may refuse the key with a 400 (Google): the turn's own verdict, kept on the row, says so.
    if (getattr(entry, "extra", None) or {}).get("failure_reason") in {"auth", "auth_permanent"} and retryable:
        label, retryable = "auth failed", False
        message = f"auth failed ({getattr(entry, 'last_error_code', None)}) (re-auth may be required)"
    state = {"auth failed": "auth_failed", "rate-limited": "rate_limited"}.get(
        label, "exhausted"
    )
    return {
        "state": state,
        "code": getattr(entry, "last_error_code", None),
        "reason": getattr(entry, "last_error_reason", None),
        "retry_at": exhausted_until(entry) if retryable else None,
        "message": message,
    }


#: How many trailing characters of a credential a preview may show. Matches the
#: dashboard's existing rule (`web_server_oauth.py::_truncate_token`), deliberately
#: SHORTER than its 6 because this payload is consumed by a GUI that only needs
#: to tell two keys apart, not to identify one out of context.
_TOKEN_PREVIEW_CHARS = 4


def credential_token_preview(entry) -> Optional[str]:
    """``…abcd`` — the last few characters of a pooled credential, or None.

    This is the ONLY function in the provider-visibility payload that reads a
    credential value, and it is written so that no input can make it emit more
    than [_TOKEN_PREVIEW_CHARS] characters:

    * a value shorter than 2× the preview length yields None rather than a
      short secret rendered nearly whole — a 6-character key must not become
      its own preview;
    * a non-string (the Entra-ID bearer *callable*, for instance) yields None
      and is NEVER invoked;
    * every failure path yields None.

    A preview is not a fallback for an absent value: absence is None, and the
    client renders "no preview" rather than an empty-looking secret.
    """
    try:
        raw = getattr(entry, "access_token", None)
        if not isinstance(raw, str):
            return None
        value = raw.strip()
        if len(value) < _TOKEN_PREVIEW_CHARS * 2:
            return None
        return f"…{value[-_TOKEN_PREVIEW_CHARS:]}"
    except Exception:
        return None


#: The health states that say a TOKEN was refused, not a window spent: a dead
#: grant, or a 401/403 the pool classified ``auth failed``. A 429 is a fact about
#: the account's window and never makes a sibling profile's copy read expired.
_REFUSED_STATES = {"dead": 2, "auth_failed": 1}


def token_digest(token) -> Optional[str]:
    """sha256 of a credential, compared in memory only and never emitted."""
    if not isinstance(token, str) or not token.strip():
        return None
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def namespace_auth_stores() -> list[tuple[str, dict]]:
    """``(profile, auth.json)`` for the namespace root and every profile under it.

    Read as plain JSON (never ``load_pool``, which binds to ONE home and may
    write); an unreadable store is skipped. A host secure store (the phone
    edition) has no sibling profiles on disk, so it answers nothing.
    """
    from agent_runtime.secret_files import secret_files
    from hermes_constants import get_default_hermes_root, get_hermes_home

    if secret_files.bound():
        return []
    root = get_default_hermes_root(home=get_hermes_home())
    paths: list[tuple[str, Path]] = [("root", root / "auth.json")]
    profiles = root / "profiles"
    if profiles.is_dir():
        paths += [(child.name, child / "auth.json") for child in sorted(profiles.iterdir()) if child.is_dir()]
    stores = []
    for profile, path in paths:
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(raw, dict) and isinstance(raw.get("credential_pool"), dict):
            stores.append((profile, raw))
    return stores


def refused_tokens(provider: str, stores: Optional[list[tuple[str, dict]]] = None) -> dict[str, dict]:
    """``{token digest: {state, code, profile}}`` — the worst refusal any profile
    under the namespace root recorded for each of ``provider``'s tokens
    (RT-CONNECTIONS-SHOWS-EXPIRED-LOGIN-CONNECTED).

    One token copied into several profiles' ``.env`` is one credential: the pool
    that tried it and was refused is the only one that knows, so every other
    profile's pool kept reading it healthy. The state is read through
    [_credential_health], the one classification of a pooled entry.
    """
    from agent.credential_pool import PooledCredential

    worst: dict[str, dict] = {}
    for profile, raw in namespace_auth_stores() if stores is None else stores:
        entries = raw["credential_pool"].get(provider)
        for payload in entries if isinstance(entries, list) else ():
            if not isinstance(payload, dict):
                continue
            digest = token_digest(payload.get("access_token"))
            if digest is None:
                continue
            try:
                health = _credential_health(PooledCredential.from_dict(provider, payload))
            except Exception:
                continue
            rank = _REFUSED_STATES.get(health["state"], 0)
            held = worst.get(digest)
            if rank and (held is None or rank > _REFUSED_STATES[held["state"]]):
                worst[digest] = {"state": health["state"], "code": health.get("code"), "profile": profile}
    return worst


def _login_expired(health: dict, refusal: dict) -> dict:
    """A static env token some profile's pool refused: expired, whatever this pool read."""
    return {
        "state": "dead",
        "code": refusal.get("code") if refusal.get("code") is not None else health.get("code"),
        "reason": "login_expired",
        "retry_at": None,
        "message": f"Login expired — sign in again (refused in profile {refusal['profile']})",
    }


def folded_health(entry, refused: dict[str, dict]) -> dict:
    """[_credential_health], with an ``env:*`` token any sibling profile refused read as expired."""
    health = _credential_health(entry)
    if not str(getattr(entry, "source", "") or "").startswith("env:"):
        return health
    refusal = refused.get(token_digest(getattr(entry, "access_token", None)) or "")
    return _login_expired(health, refusal) if refusal else health
