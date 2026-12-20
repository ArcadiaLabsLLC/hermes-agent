"""Signed short-lived reviews and durable, content-bound edit receipts.

The signing key belongs to this serving process. A restart invalidates outstanding approvals.
Already settled operation IDs remain replayable without authorizing another write.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import hmac
import json
import secrets
import time

from agent_runtime.agents.identity.edits.contracts import AgentEditRefused, fingerprint, nonblank, require_shape
from agent_runtime.agents.locations import identity_data_path
from agent_runtime.chats import current_chat_principal
from utils import atomic_json_write

__layer__ = "stores"
_SECRET = secrets.token_bytes(32)
_PREIMAGE = ContextVar("agent_edit_preimage", default=None)


def principal(authority, scope):
    """The review actor: the serve's ``AuthorizedCaller``'s caller and the scope; no authority, no actor."""
    caller = getattr(authority, "caller", None)
    if caller is None:
        raise AgentEditRefused("scope_denied")
    owner = current_chat_principal()
    if owner:
        owner.require_live()
        if owner.client_scope and scope and scope != owner.client_scope:
            raise AgentEditRefused("scope_denied")
        scope = owner.client_scope or scope
    return fingerprint([caller.kind, caller.device_id, caller.peer_install_id, caller.computer_id,
                        caller.device_tier, caller.computer_grant, scope,
                        owner.peer_install_id if owner else None, owner.peer_session_id if owner else None])


def issue(review):
    expires = int(time.time()) + 300
    raw = json.dumps({**review, "expires": expires, "nonce": secrets.token_hex(16)}, sort_keys=True, separators=(",", ":")).encode()
    signed = hmac.digest(_SECRET, raw, "sha256") + raw
    return base64.urlsafe_b64encode(signed).decode(), datetime.fromtimestamp(expires, timezone.utc).isoformat()


def verified(review):
    require_shape(review, ("token", "request_id", "choice"), ("token", "request_id", "choice"))
    nonblank(review["request_id"], "request_id", 240)
    try:
        token = nonblank(review["token"], "token", 16384)
        signed = base64.b64decode(token, altchars=b"-_", validate=True)
        mac, raw = signed[:32], signed[32:]
        if not hmac.compare_digest(mac, hmac.digest(_SECRET, raw, "sha256")):
            raise AgentEditRefused("review_invalid")
        body = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise AgentEditRefused("review_invalid") from exc
    if time.time() >= body["expires"]:
        raise AgentEditRefused("review_expired")
    if review["choice"] not in body["choices"]:
        raise AgentEditRefused("choice_not_allowed")
    return body


@contextmanager
def guard_preimage(images, *, before_write=None):
    token = _PREIMAGE.set((images, before_write))
    try:
        yield
    finally:
        _PREIMAGE.reset(token)


def check_preimage(kind, key, stored):
    """Inside the existing leaf write lock. Never acquire a second lock here."""
    guard = _PREIMAGE.get()
    if guard is None:
        return
    images, before_write = guard
    if (kind, key) not in images:
        return
    if images[kind, key] != fingerprint(stored):
        raise AgentEditRefused("review_stale")
    if before_write is not None:
        before_write()


class EditReceipt:
    def __init__(self, request_id, actor, method, params):
        self.request_id = nonblank(request_id, "request_id", 240)
        self.path = identity_data_path("receipts", fingerprint([actor, request_id]))
        from agent_runtime.install_roots import read_install_identity
        from agent_runtime.install_roots import roots
        installation = read_install_identity(roots.store_root()).install_id
        if not installation:
            raise AgentEditRefused("installation_unavailable")
        self.digest = fingerprint([installation, method, params])
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            state = {}
        except (ValueError, OSError) as exc:
            raise AgentEditRefused("recovery_required", -32000, rolled_back=False) from exc
        else:
            if not isinstance(state, dict) or not state.get("phase") or not state.get("digest"):
                raise AgentEditRefused("recovery_required", -32000, rolled_back=False)
        if state and state.get("digest") != self.digest:
            raise AgentEditRefused("idempotency_conflict")
        self.state = state
        self.token_path = identity_data_path("reviews", fingerprint(params["review"]["token"]))

    def save(self, phase, **results):
        if not self.state:
            # Serialized by identity-edits. Never allow a consumed approval to
            # authorize another operation, even if the source is unchanged.
            if self.token_path.exists():
                raise AgentEditRefused("review_consumed")
            atomic_json_write(self.token_path, {"digest": self.digest})
        state = dict(self.state, digest=self.digest, phase=phase, **results)
        atomic_json_write(self.path, state)
        self.state = state
