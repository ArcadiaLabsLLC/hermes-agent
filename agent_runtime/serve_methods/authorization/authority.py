"""The one mint of an ``AuthorizedCaller``: the policy's decision, and on an allow the token a guarded feature requires.

``authorize`` answers exactly what the decision answers; only its allow carries ``authority``. The token's
``permits`` re-asks the pure decision (never this mint) for the same caller, live, so a feature's own method and tier
are decided whoever called it, without the feature importing the policy.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from agent_runtime.serve_methods.authorization.decision import authorize_call
from agent_runtime.vocabulary import AuthorizedCaller, CallAuthorization, RpcCaller

__layer__ = "lanes"

__all__ = ["authorize"]

_MINT = object()


class _ServeAuthority(AuthorizedCaller):
    __slots__ = ("_caller", "_method", "_tier")

    def __init__(self, key: object, caller: RpcCaller, method: str, tier: str) -> None:
        # MUTATION: drop this check and test_only_the_serve_mints_an_authority sees a hand-built token accepted.
        if key is not _MINT:
            raise TypeError("an AuthorizedCaller is minted by authorize(), never constructed")
        object.__setattr__(self, "_caller", caller)
        object.__setattr__(self, "_method", method)
        object.__setattr__(self, "_tier", tier)

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("an AuthorizedCaller is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("an AuthorizedCaller is immutable")

    def __reduce__(self) -> Any:
        raise TypeError("an AuthorizedCaller is never copied or pickled")

    def __reduce_ex__(self, protocol: Any) -> Any:
        raise TypeError("an AuthorizedCaller is never copied or pickled")

    def __repr__(self) -> str:
        return f"AuthorizedCaller({self._caller.kind}, {self._method}, {self._tier})"

    @property
    def caller(self) -> RpcCaller:
        return self._caller

    @property
    def method(self) -> str:
        return self._method

    @property
    def tier(self) -> str:
        return self._tier

    def permits(self, method: str, tier: str) -> CallAuthorization:
        # MUTATION: answer the mint-time verdict instead and test_an_authority_is_asked_again_for_each_call sees a
        # peer's ping token run a console verb.
        return authorize_call(tier, self._caller, method=method)


def authorize(tier: str, caller: RpcCaller | None, *, method: str) -> CallAuthorization:
    """May *caller* run *method* at *tier*: the decision, and on an allow the minted ``authority``."""

    decision = authorize_call(tier, caller, method=method)
    if not decision.ok or caller is None:
        return decision
    return replace(decision, authority=_ServeAuthority(_MINT, caller, method, decision.tier))
