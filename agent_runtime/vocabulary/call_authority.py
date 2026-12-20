"""The serve's answer to "may this caller run this call", and the authority a feature requires to run one.

Plan: ``docs/agent-runtime-harness/planned/call-authorization-option-a.md`` (owner ruling 2026-12-19, option A).
The call policy lives in the serve (``agent_runtime.serve.authorization``); a feature below the serve never imports
it. A guarded feature function takes an :class:`AuthorizedCaller` instead and checks it with
:func:`authority_refusal`, which asks the policy again through the token itself, so the feature's own method and tier
are still decided whoever called it (Stage A6's property) with no upward import.

Only the serve's mint module can make an :class:`AuthorizedCaller`: the base refuses construction, admits one
subclass by module name, and :func:`authority_refusal` accepts that exact class and nothing that merely looks like it
(a ``Mock(spec=...)`` passes ``isinstance``). This guards against a lane that forgot to ask, a handler reached around
the dispatcher and a ``None`` that used to mean the machine owner; in-process code is trusted against malice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_runtime.vocabulary.callers import CALLER_UNKNOWN, RpcCaller

__layer__ = "models"

__all__ = [
    "AUTHORITY_MODULE",
    "REASON_SCOPE_DENIED",
    "REASON_UNKNOWN_TIER",
    "AuthorizedCaller",
    "CallAuthorization",
    "authority_refusal",
]

#: The caller does not hold the tier this verb wants. CONTRACT, not prose: Eternia's decoders branch on
#: ``data.reason`` first and the numeric code second, so this string is as much a shape as the frame around it.
REASON_SCOPE_DENIED = "scope_denied"
#: The verb declared a tier this build does not know: a programming error surfaced as a refusal, never an allow.
REASON_UNKNOWN_TIER = "unknown_tier"

#: The one module allowed to define the concrete authority: the serve's mint.
AUTHORITY_MODULE = "agent_runtime.serve.authorization.authority"


@dataclass(frozen=True, slots=True)
class CallAuthorization:
    """The answer, with the reason spelled for a machine.

    ``authority`` is set only on an allow from the serve's mint; an ``ok=True`` answer built anywhere else grants
    nothing, because no guarded function accepts a ``CallAuthorization`` in place of an :class:`AuthorizedCaller`.
    """

    ok: bool
    reason: str
    tier: str
    caller_kind: str
    #: The operator-facing sentence, when the dispatcher's default one would be WRONG rather than merely terse.
    #: Prose only, and deliberately not on :meth:`refusal_data`: ``reason`` is the contract a client branches on.
    detail: str | None = None
    authority: AuthorizedCaller | None = None

    def refusal_data(self) -> dict[str, Any]:
        """The ``data`` block of the typed refusal. ``reason`` leads because that is what a client branches on."""

        return {"reason": self.reason, "tier": self.tier, "caller": self.caller_kind}


class AuthorizedCaller:
    """Proof the serve's policy allowed a call for :attr:`caller`; constructed only by the serve's mint.

    ``caller`` is what the transport proved, ``method`` and ``tier`` the call the token was minted for.
    :meth:`permits` re-asks the policy, live, for this same caller.
    """

    __slots__ = ()
    #: The admitted concrete class, recorded when :data:`AUTHORITY_MODULE` defines it (again on a re-import).
    _admitted: type | None = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        # MUTATION: drop this check and test_only_the_serve_mints_an_authority sees a feature's subclass accepted.
        if cls.__module__ != AUTHORITY_MODULE:
            raise TypeError(f"only {AUTHORITY_MODULE} may define an AuthorizedCaller")
        super().__init_subclass__(**kwargs)
        AuthorizedCaller._admitted = cls

    def __new__(cls, *args: Any, **kwargs: Any) -> AuthorizedCaller:
        if cls is AuthorizedCaller:
            raise TypeError("AuthorizedCaller is minted by the serve, never constructed")
        return super().__new__(cls)

    @property
    def caller(self) -> RpcCaller:
        raise NotImplementedError

    @property
    def method(self) -> str:
        raise NotImplementedError

    @property
    def tier(self) -> str:
        raise NotImplementedError

    def permits(self, method: str, tier: str) -> CallAuthorization:
        raise NotImplementedError


def authority_refusal(authority: Any, *, method: str, tier: str) -> CallAuthorization | None:
    """``None`` when *authority* is the serve's own token and its policy allows *method* at *tier*; the refusal else.

    A missing, raw-caller, dict or look-alike authority is refused ``scope_denied`` as an ``unknown`` caller.
    """

    admitted = AuthorizedCaller._admitted
    # MUTATION: use isinstance here and test_a_look_alike_authority_is_refused sees a Mock(spec=...) run the call.
    if admitted is None or type(authority) is not admitted:
        return CallAuthorization(ok=False, reason=REASON_SCOPE_DENIED, tier=tier, caller_kind=CALLER_UNKNOWN)
    answer = authority.permits(method, tier)
    if type(answer) is CallAuthorization and answer.ok is True:
        return None
    if type(answer) is CallAuthorization:
        return answer
    return CallAuthorization(ok=False, reason=REASON_SCOPE_DENIED, tier=tier, caller_kind=CALLER_UNKNOWN)
