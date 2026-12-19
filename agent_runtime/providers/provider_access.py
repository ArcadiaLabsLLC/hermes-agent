"""The readiness and access words: a provider's readiness, a login lane's, and the runtime's access word from its lanes."""

from __future__ import annotations

from typing import Optional

__layer__ = "stores"
__all__ = [
    "ACCESS_ATTENTION_REQUIRED",
    "ACCESS_READY",
    "ACCESS_REAUTHENTICATION_REQUIRED",
    "ACCESS_SIGN_IN_REQUIRED",
    "ACCESS_TEMPORARILY_UNAVAILABLE",
    "HIDDEN_LANES",
    "READINESS_AUTH_FAILED",
    "READINESS_NOT_CONNECTED",
    "READINESS_NO_MODELS",
    "READINESS_QUOTA_EXHAUSTED",
    "READINESS_READY",
    "READINESS_SIGNED_IN_UNVERIFIED",
    "credential_issue",
    "in_use",
    "login_readiness",
    "provider_access",
    "provider_readiness",
]

#: A provider's readiness words (row RT-FU-ETERNIA-READS-EACH-PROVIDERS-READINESS-FROM-THE-PROVIDER-LIST):
#: Hermes' one answer to "can a turn run on this provider now", which Eternia shows on every page.
READINESS_READY = "ready"
READINESS_SIGNED_IN_UNVERIFIED = "signed_in_unverified"
READINESS_NO_MODELS = "no_models"
READINESS_QUOTA_EXHAUSTED = "quota_exhausted"
READINESS_AUTH_FAILED = "auth_failed"
READINESS_NOT_CONNECTED = "not_connected"

#: A credential's health state -> the readiness it gives its provider when it is the one turns spend.
_HEALTH_READINESS = {
    "exhausted": READINESS_QUOTA_EXHAUSTED,
    "rate_limited": READINESS_QUOTA_EXHAUSTED,
    "auth_failed": READINESS_AUTH_FAILED,
    "dead": READINESS_AUTH_FAILED,  # a dead grant, and a login some profile refused (``_login_expired``)
}


def in_use(credentials: list[dict]) -> dict:
    """The credential turns spend: the selected one, else the first."""
    return next((c for c in credentials if c.get("selected")), credentials[0])


def _catalog_readiness(model_picker: Optional[dict]) -> str:
    """A signed-in provider's readiness, judged by its model-picker catalog alone."""
    mode = (model_picker or {}).get("catalog_mode")
    if mode == "verified":
        return READINESS_READY if model_picker.get("model_ids") else READINESS_NO_MODELS
    if mode == "unavailable":
        return READINESS_NO_MODELS
    return READINESS_SIGNED_IN_UNVERIFIED


def provider_readiness(credentials: list[dict], model_picker: Optional[dict]) -> str:
    """One provider's readiness, from its credentials' folded health and its model-picker catalog.

    The credential turns spend (the selected one, else the first) decides first: spent or rate
    limited is ``quota_exhausted``, refused or expired is ``auth_failed``; a provider with no
    credential is ``not_connected``. A healthy one is then judged by its catalog: a ``verified`` catalog with
    models is ``ready``, with none (or an ``unavailable`` one) ``no_models``, and a ``reference`` or
    unknown catalog ``signed_in_unverified`` (listed models this account is not verified to reach)."""

    if not credentials:
        return READINESS_NOT_CONNECTED
    verdict = _HEALTH_READINESS.get(in_use(credentials)["health"]["state"])
    return verdict if verdict is not None else _catalog_readiness(model_picker)


def login_readiness(logged_in: bool, model_picker: Optional[dict]) -> str:
    """A login-only lane's readiness: its login's own state, then its catalog like a healthy credential.

    A signed-in singleton login (Nous, Codex, Qwen, MiniMax with no pool row) reads signed in;
    only a login that is not signed in is ``not_connected``."""
    # MUTATION: answer READINESS_NOT_CONNECTED always and test_a_logged_in_login_only_lane_reads_signed_in reddens.
    return _catalog_readiness(model_picker) if logged_in else READINESS_NOT_CONNECTED


#: Provider ids never listed as a lane, connected or not (owner 2026-11-16,
#: MC-PROVIDER-CONNECTIONS-HIDE-CLAUDE-CODE-AND-COMMANDCODE): ``claude-code`` reuses an installed
#: Claude Code app's sign-in, which the Anthropic Account connection never borrows, and
#: ``commandcode-anthropic`` is the CommandCode gateway's Claude endpoint. Exact ids: ``anthropic``
#: stays listed.
HIDDEN_LANES = frozenset({"claude-code", "commandcode-anthropic"})

#: The whole runtime's access word, from its lanes' readiness: can any turn run at all, and if not, why.
ACCESS_READY = "ready"
ACCESS_REAUTHENTICATION_REQUIRED = "reauthentication_required"
ACCESS_TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
ACCESS_ATTENTION_REQUIRED = "attention_required"
ACCESS_SIGN_IN_REQUIRED = "sign_in_required"

_USABLE = {READINESS_READY, READINESS_SIGNED_IN_UNVERIFIED}


def provider_access(lanes: list[dict]) -> str:
    """``ready`` when some lane can take a turn; else the most actionable reason none can:
    a refused sign-in, then a spent quota, then a signed-in lane with no models, else sign in."""
    words = {lane["readiness"] for lane in lanes}
    # MUTATION: drop this line and test_the_runtime_access_word_names_why_no_turn_can_run reddens.
    if words & _USABLE:
        return ACCESS_READY
    for word, access in ((READINESS_AUTH_FAILED, ACCESS_REAUTHENTICATION_REQUIRED),
                         (READINESS_QUOTA_EXHAUSTED, ACCESS_TEMPORARILY_UNAVAILABLE),
                         (READINESS_NO_MODELS, ACCESS_ATTENTION_REQUIRED)):
        if word in words:
            return access
    return ACCESS_SIGN_IN_REQUIRED


def credential_issue(readiness: str, credentials: list[dict]) -> Optional[dict]:
    """``{state, message}`` of the credential that keeps a pool lane from a turn, else None.
    It is the credential turns spend, the one whose health decided a spent or refused readiness."""
    # MUTATION: return None always and test_a_spent_or_refused_lane_carries_its_issue reddens.
    if readiness not in (READINESS_QUOTA_EXHAUSTED, READINESS_AUTH_FAILED):
        return None
    health = in_use(credentials)["health"]
    return {"state": health["state"], "message": health.get("message") or ""}
