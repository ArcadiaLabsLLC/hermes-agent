"""Which account or plan lane a chat bills: the next turn's, before it is sent, and each provider call's, as it is made.

RT-FU-A-CHATS-USAGE-NAMES-THE-EXACT-BILLED-LANE. One lane answer, in one of three states:

* ``account``: a credential-pool entry. ``account_id`` is upstream's own account id for that entry (the
  ``accounts[].id`` the picker's ``provider_usage`` rows carry), read through the upstream door and never
  minted here, so two lanes sharing a label stay two ids. ``kind`` is ``plan`` (a signed-in account) or
  ``api_key``.
* ``provider``: the provider's one credential outside any pool (a key from ``.env`` or config); it joins the
  provider's single-account ``provider_usage`` gauge (``windows``).
* ``unattributed``: no lane can be named, with its ``reason``: ``no_model`` (nothing resolved),
  ``no_available_credential`` (every pool entry is cooling or dead) or ``not_recorded`` (a call made where no
  lane reader was bound).

Key, token and credential text never leave: only the opaque id, the provider id and the kind.
"""

from __future__ import annotations

from typing import Any, Optional

__layer__ = "stores"

__all__ = ["call_billed_lane", "next_turn_billed_lane", "unattributed_lane"]


def unattributed_lane(reason: str) -> dict[str, str]:
    return {"state": "unattributed", "reason": reason}


def _entry_lane(provider: str, entry: Any) -> dict[str, Any]:
    from agent.credential_pool import AUTH_TYPE_OAUTH
    from agent_runtime.upstream_doors import account_identity_id

    # MUTATION: answer ``entry.id`` here and test_two_lanes_of_one_label_are_billed_by_their_own_account_ids reddens
    # (the id stops joining ``provider_usage``'s accounts).
    return {"state": "account", "provider_id": provider, "account_id": account_identity_id(provider, entry),
            "kind": "plan" if entry.auth_type == AUTH_TYPE_OAUTH else "api_key"}


def next_turn_billed_lane(provider: Optional[str], model: Optional[str]) -> dict[str, Any]:
    """The lane the next turn on ``provider``/``model`` bills, read without touching the pool.

    The pool's ``choose`` is the pick its ``select`` would make now, without counting, rotating, refreshing or
    saving (under the ``random`` strategy a later ``select`` may differ). Call it under the chat's profile."""
    from agent.credential_pool import load_pool

    if not provider or not model:
        return unattributed_lane("no_model")
    pool = load_pool(provider)
    if not pool.has_credentials():
        return {"state": "provider", "provider_id": provider}
    # MUTATION: take ``pool.entries()[0]`` and the test's cooled-down first lane is still named, red.
    entry = pool.choose(model=model)
    return _entry_lane(provider, entry) if entry is not None else unattributed_lane("no_available_credential")


def call_billed_lane(agent: Any) -> dict[str, Any]:
    """The lane ``agent``'s provider call bills now: the pool entry whose key it sends, else its provider's one key."""
    pool = getattr(agent, "_credential_pool", None)
    provider = getattr(pool, "provider", None) or getattr(agent, "provider", None)
    if not provider:
        return unattributed_lane("no_model")
    entry_id = pool.entry_id_for_api_key(getattr(agent, "api_key", None)) if pool is not None else None
    entry = next((e for e in pool.entries() if e.id == entry_id), None) if entry_id else None
    return _entry_lane(provider, entry) if entry is not None else {"state": "provider", "provider_id": provider}
